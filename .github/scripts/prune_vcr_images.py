#!/usr/bin/env python3
"""Vercel 컨테이너 저장소(VCR)의 오래된 이미지를 지운다.

배포마다 백엔드 이미지가 하나씩 쌓이고, 저장소가 가득 차면(50개) 다음 배포의
이미지 푸시가 거부된다. Vercel에는 자동 보존 정책이 없어서 이 스크립트로 정리한다.

남기는 것:
  - 최근 KEEP개 (생성 시각 기준)
  - 지금 프로덕션 배포가 쓰는 이미지 (커밋 SHA 앞 12자리 태그)
  - 최근 프로덕션 배포 PROTECT_PRODUCTION개의 이미지 (롤백 대상)
나머지는 지운다. 지금 프로덕션 이미지를 찾지 못하면 아무것도 지우지 않고 실패한다.

환경변수:
  VERCEL_TOKEN        필수. 팀 범위 토큰
  VERCEL_TEAM_ID      필수
  VERCEL_PROJECT_ID   필수
  VCR_REPOSITORY      기본 backend
  KEEP                기본 10
  PROTECT_PRODUCTION  기본 3
  DRY_RUN             true면 지우지 않고 목록만 출력
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

API = "https://api.vercel.com"
RETRY_STATUS = {429, 500, 502, 503, 504}
ATTEMPTS = 3

# 이미지를 남기는 이유
PRODUCTION = "프로덕션"
RECENT = "최근"
ROLLBACK = "롤백 대상"


class PruneError(Exception):
    """정리를 계속할 수 없다. 메시지를 출력하고 실패로 끝낸다."""


class ApiError(PruneError):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


# ── 설정 ──────────────────────────────────────────────────────────────


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, "").strip() or default
    if value is None:
        raise PruneError(f"환경변수 {name} 이(가) 없습니다.")
    return value


def env_int(name: str, default: str, minimum: int) -> int:
    try:
        value = int(env(name, default))
    except ValueError:
        raise PruneError(f"{name}은(는) 정수여야 합니다.") from None
    if value < minimum:
        raise PruneError(f"{name}은(는) {minimum} 이상이어야 합니다.")
    return value


@dataclass(frozen=True)
class Config:
    token: str
    team_id: str
    project_id: str
    repository: str
    keep: int
    protect_production: int
    dry_run: bool

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            token=env("VERCEL_TOKEN"),
            team_id=env("VERCEL_TEAM_ID"),
            project_id=env("VERCEL_PROJECT_ID"),
            repository=env("VCR_REPOSITORY", "backend"),
            keep=env_int("KEEP", "10", minimum=1),
            protect_production=env_int("PROTECT_PRODUCTION", "3", minimum=1),
            dry_run=env("DRY_RUN", "false").lower() in ("1", "true", "yes"),
        )


# ── Vercel API ────────────────────────────────────────────────────────


class Vercel:
    def __init__(self, token: str, team_id: str, project_id: str, repository: str):
        self.token = token
        self.team_id = team_id
        self.project_id = project_id
        self.images_path = f"/v1/vcr/repository/{repository}/images"

    def request(self, method: str, path: str, **params: str) -> dict:
        """일시적 오류(429, 5xx, 네트워크)는 ATTEMPTS번까지 다시 시도한다."""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._send(method, path, params)
            except ApiError as error:
                if not error.retryable or attempt == ATTEMPTS:
                    raise
                time.sleep(2**attempt)
        raise AssertionError("unreachable")

    def _send(self, method: str, path: str, params: dict[str, str]) -> dict:
        query = urllib.parse.urlencode({"teamId": self.team_id, **params})
        request = urllib.request.Request(
            f"{API}{path}?{query}",
            method=method,
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read()
            return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:500]
            raise ApiError(
                f"{method} {path} -> HTTP {error.code}: {detail}",
                status=error.code,
                retryable=error.code in RETRY_STATUS,
            ) from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ApiError(f"{method} {path} -> {error}", retryable=True) from None

    def current_production(self) -> tuple[str, str]:
        """지금 프로덕션 배포의 (배포 id, 커밋 SHA)."""
        project = self.request("GET", f"/v9/projects/{self.project_id}")
        production = (project.get("targets") or {}).get("production") or {}
        sha = commit_sha(production)
        if not sha:
            raise PruneError(
                "프로덕션 배포의 커밋 SHA를 찾지 못했습니다. 아무것도 지우지 않습니다."
            )
        return production.get("id", ""), sha

    def recent_production_shas(self, count: int) -> list[str]:
        """최근 프로덕션 배포(READY) count개의 커밋 SHA."""
        page = self.request(
            "GET",
            "/v6/deployments",
            projectId=self.project_id,
            target="production",
            state="READY",
            limit=str(count),
        )
        shas = [commit_sha(deployment) for deployment in page.get("deployments", [])]
        return [sha for sha in shas if sha]

    def list_images(self) -> list[dict]:
        images: list[dict] = []
        cursor = None
        while True:
            params = {"projectId": self.project_id, "limit": "100"}
            if cursor:
                params["cursor"] = cursor
            page = self.request("GET", self.images_path, **params)
            images.extend(page.get("images", []))
            next_cursor = page.get("nextCursor")
            if not next_cursor or next_cursor == cursor:
                return images
            cursor = next_cursor

    def delete_image(self, image_id: str) -> None:
        try:
            self.request("DELETE", f"{self.images_path}/{image_id}", projectId=self.project_id)
        except ApiError as error:
            # 다시 시도하는 사이 이미 지워졌으면 성공으로 본다.
            if error.status != 404:
                raise


def commit_sha(deployment: dict) -> str:
    return (deployment.get("meta") or {}).get("githubCommitSha") or ""


# ── 선택 규칙 ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Plan:
    keep: list[tuple[dict, str]]  # (이미지, 남기는 이유), 최신순
    delete: list[dict]  # 최신순


def tagged_with(image: dict, shas: list[str]) -> bool:
    """이미지 태그는 커밋 SHA 앞 12자리다."""
    tags = image.get("tags") or []
    return any(len(tag) >= 7 and sha.startswith(tag) for tag in tags for sha in shas)


def make_plan(
    images: list[dict], current_sha: str, rollback_shas: list[str], keep_count: int
) -> Plan:
    """남길 이미지와 지울 이미지를 고른다.

    지금 프로덕션 이미지가 없으면 PruneError를 낸다.
    """
    keep: list[tuple[dict, str]] = []
    delete: list[dict] = []
    ordered = sorted(images, key=lambda image: image["createdAt"], reverse=True)
    for index, image in enumerate(ordered):
        if tagged_with(image, [current_sha]):
            keep.append((image, PRODUCTION))
        elif index < keep_count:
            keep.append((image, RECENT))
        elif tagged_with(image, rollback_shas):
            keep.append((image, ROLLBACK))
        else:
            delete.append(image)

    if not any(reason == PRODUCTION for _, reason in keep):
        raise PruneError(
            f"프로덕션 이미지(태그 {current_sha[:12]})를 저장소에서 찾지 못했습니다. "
            "아무것도 지우지 않습니다."
        )
    return Plan(keep, delete)


# ── 실행 ──────────────────────────────────────────────────────────────


def describe(image: dict) -> str:
    tags = ",".join(image.get("tags") or []) or "(태그 없음)"
    return f"{image['id']}  {image['createdAt']}  {tags}"


def report(plan: Plan) -> None:
    total = len(plan.keep) + len(plan.delete)
    print(f"전체 {total}개 / 남길 것 {len(plan.keep)}개 / 지울 것 {len(plan.delete)}개")
    for image, reason in plan.keep:
        print(f"  남김({reason})  {describe(image)}")
    for image in plan.delete:
        print(f"  지움  {describe(image)}")


def apply(vercel: Vercel, plan: Plan) -> int:
    """지울 이미지를 지우고 실패한 개수를 돌려준다."""
    failed = 0
    for image in plan.delete:
        try:
            vercel.delete_image(image["id"])
        except ApiError as error:
            failed += 1
            print(f"삭제 실패: {error}", file=sys.stderr)
    print(f"삭제 {len(plan.delete) - failed}개 완료, 실패 {failed}개")
    return failed


def main() -> int:
    config = Config.from_env()
    vercel = Vercel(config.token, config.team_id, config.project_id, config.repository)

    deployment_id, current_sha = vercel.current_production()
    print(f"프로덕션 배포: {deployment_id} (커밋 {current_sha[:12]})")
    rollback_shas = vercel.recent_production_shas(config.protect_production)

    plan = make_plan(vercel.list_images(), current_sha, rollback_shas, config.keep)
    report(plan)

    if config.dry_run:
        print("DRY_RUN: 지우지 않았습니다.")
        return 0
    return 1 if apply(vercel, plan) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PruneError as error:
        sys.exit(str(error))
