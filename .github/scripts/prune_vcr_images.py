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

API = "https://api.vercel.com"
RETRY_STATUS = {429, 500, 502, 503, 504}
ATTEMPTS = 3


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, "").strip() or default
    if value is None:
        sys.exit(f"환경변수 {name} 이(가) 없습니다.")
    return value


def env_int(name: str, default: str, minimum: int) -> int:
    try:
        value = int(env(name, default))
    except ValueError:
        sys.exit(f"{name}은(는) 정수여야 합니다.")
    if value < minimum:
        sys.exit(f"{name}은(는) {minimum} 이상이어야 합니다.")
    return value


class Vercel:
    def __init__(self, token: str, team_id: str, project_id: str, repository: str):
        self.token = token
        self.team_id = team_id
        self.project_id = project_id
        self.repository = repository

    def request(self, method: str, path: str, **params: str) -> dict:
        query = urllib.parse.urlencode({"teamId": self.team_id, **params})
        request = urllib.request.Request(
            f"{API}{path}?{query}",
            method=method,
            headers={"Authorization": f"Bearer {self.token}"},
        )
        for attempt in range(1, ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read()
                return json.loads(body) if body.strip() else {}
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "replace")[:500]
                failure = ApiError(f"{method} {path} -> HTTP {error.code}: {detail}", error.code)
                retry = error.code in RETRY_STATUS
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
                failure = ApiError(f"{method} {path} -> {error}")
                retry = True
            if not retry or attempt == ATTEMPTS:
                raise failure
            time.sleep(2**attempt)
        raise AssertionError("unreachable")

    def list_images(self) -> list[dict]:
        images: list[dict] = []
        cursor = None
        while True:
            params = {"projectId": self.project_id, "limit": "100"}
            if cursor:
                params["cursor"] = cursor
            page = self.request("GET", f"/v1/vcr/repository/{self.repository}/images", **params)
            images.extend(page.get("images", []))
            next_cursor = page.get("nextCursor")
            if not next_cursor or next_cursor == cursor:
                return images
            cursor = next_cursor

    def current_production_sha(self) -> str:
        project = self.request("GET", f"/v9/projects/{self.project_id}")
        production = (project.get("targets") or {}).get("production") or {}
        sha = (production.get("meta") or {}).get("githubCommitSha") or ""
        if not sha:
            sys.exit("프로덕션 배포의 커밋 SHA를 찾지 못했습니다. 아무것도 지우지 않습니다.")
        print(f"프로덕션 배포: {production.get('id')} (커밋 {sha[:12]})")
        return sha

    def recent_production_shas(self, count: int) -> list[str]:
        page = self.request(
            "GET",
            "/v6/deployments",
            projectId=self.project_id,
            target="production",
            state="READY",
            limit=str(count),
        )
        shas = [
            (deployment.get("meta") or {}).get("githubCommitSha") or ""
            for deployment in page.get("deployments", [])
        ]
        return [sha for sha in shas if sha]

    def delete_image(self, image_id: str) -> None:
        try:
            self.request(
                "DELETE",
                f"/v1/vcr/repository/{self.repository}/images/{image_id}",
                projectId=self.project_id,
            )
        except ApiError as error:
            # 다시 시도하는 사이 이미 지워졌으면 성공으로 본다.
            if error.status != 404:
                raise


def tagged_with(image: dict, shas: list[str]) -> bool:
    """이미지 태그는 커밋 SHA 앞 12자리다."""
    return any(
        len(tag) >= 7 and sha.startswith(tag) for tag in image.get("tags") or [] for sha in shas
    )


def select(
    images: list[dict], current_sha: str, rollback_shas: list[str], keep_count: int
) -> tuple[list[dict], list[dict], set[str]]:
    """남길 이미지, 지울 이미지, 지금 프로덕션 이미지 id를 돌려준다.

    지금 프로덕션 이미지가 없으면 ValueError를 낸다.
    """
    ordered = sorted(images, key=lambda image: image["createdAt"], reverse=True)
    current = {image["id"] for image in ordered if tagged_with(image, [current_sha])}
    if not current:
        raise ValueError(
            f"프로덕션 이미지(태그 {current_sha[:12]})를 저장소에서 찾지 못했습니다. "
            "아무것도 지우지 않습니다."
        )
    protected = current | {image["id"] for image in ordered if tagged_with(image, rollback_shas)}
    keep = [
        image
        for index, image in enumerate(ordered)
        if index < keep_count or image["id"] in protected
    ]
    keep_ids = {image["id"] for image in keep}
    delete = [image for image in ordered if image["id"] not in keep_ids]
    return keep, delete, current


def describe(image: dict) -> str:
    tags = ",".join(image.get("tags") or []) or "(태그 없음)"
    return f"{image['id']}  {image['createdAt']}  {tags}"


def main() -> int:
    vercel = Vercel(
        token=env("VERCEL_TOKEN"),
        team_id=env("VERCEL_TEAM_ID"),
        project_id=env("VERCEL_PROJECT_ID"),
        repository=env("VCR_REPOSITORY", "backend"),
    )
    keep_count = env_int("KEEP", "10", minimum=1)
    protect_production = env_int("PROTECT_PRODUCTION", "3", minimum=1)
    dry_run = env("DRY_RUN", "false").lower() in ("1", "true", "yes")

    current_sha = vercel.current_production_sha()
    rollback_shas = vercel.recent_production_shas(protect_production)
    try:
        keep, delete, current = select(vercel.list_images(), current_sha, rollback_shas, keep_count)
    except ValueError as error:
        sys.exit(str(error))

    print(f"전체 {len(keep) + len(delete)}개 / 남길 것 {len(keep)}개 / 지울 것 {len(delete)}개")
    for index, image in enumerate(keep):
        if image["id"] in current:
            mark = "프로덕션"
        elif index < keep_count:
            mark = "최근"
        else:
            mark = "롤백 대상"
        print(f"  남김({mark})  {describe(image)}")
    for image in delete:
        print(f"  지움  {describe(image)}")

    if dry_run:
        print("DRY_RUN: 지우지 않았습니다.")
        return 0

    failed = 0
    for image in delete:
        try:
            vercel.delete_image(image["id"])
        except ApiError as error:
            failed += 1
            print(f"삭제 실패: {error}", file=sys.stderr)
    print(f"삭제 {len(delete) - failed}개 완료, 실패 {failed}개")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        sys.exit(str(error))
