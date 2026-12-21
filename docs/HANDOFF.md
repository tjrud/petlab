# 작업 인계

다음 세션이 이어서 할 수 있도록 지금 상태와 남은 일을 적어 둡니다. 일이 끝나면 해당 항목을 지우거나 고쳐 주세요.

마지막 확인: 2026-12-21

## 지금 상태

- **프로덕션**: https://petlab-sage.vercel.app 은 배포 `dpl_EJZibYCNeJ8rdYDvTSizo2aNPoiw`(main `874c1d2`, PR #41 2단계 부품 라이브러리)로 동작합니다.
  - `/` 와 `/api/health` 모두 200, 런타임 오류 없음.
  - 롤백 대상은 이전 배포 `dpl_5knAw5Ab2gPsok2tivAaTPQAehJN`(`bd94114`, PR #40)입니다.
- **컨테이너 저장소 `backend`**: 이미지 2개(`874c1d28e589` 프로덕션, `bd94114c460a` 이전 배포).
- **브랜치 `claude/eager-mccarthy-0779se`**: main보다 앞서 있고 PR은 아직 없습니다. 이미지 정리 워크플로와 이 문서가 들어 있습니다.

## 이번에 한 일 (2026-11-27 ~ 28)

1. **#41 프로덕션 배포 실패 원인 확인**: 빌드는 성공했지만 컨테이너 저장소가 이미지 50개로 가득 차 푸시가 거부됐습니다. 배포를 지워도 이미지는 지워지지 않았습니다.
2. **이미지 정리**: 50개 중 당시 프로덕션 이미지(`bd94114c460a`)만 남기고 49개를 지웠습니다.
3. **재배포**: 실패한 배포 `dpl_CNPbCKisqHFByMXj5ipMfwV6XsQq`를 다시 배포해 READY가 됐고, 별칭이 새 배포로 옮겨졌습니다.
4. **재발 방지**: Vercel에 보존 정책이 없어 정리 워크플로를 만들었습니다.
   - `.github/workflows/prune-vcr-images.yml`, `.github/scripts/prune_vcr_images.py`, `.github/scripts/test_prune_vcr_images.py`
   - 남기는 것: 최근 10개, 지금 프로덕션 이미지, 최근 프로덕션 배포 3개(롤백 대상)의 이미지.
   - 실제 저장소 대상 dry run과 단위 테스트(선택 규칙, 재시도·오류 처리, 페이지 넘김)로 확인했습니다.
   - GitHub Actions에서는 아직 한 번도 실행하지 못했습니다(아래 남은 일).
   - 운영 설명은 README의 "컨테이너 이미지 정리" 절에 있습니다.

## 남은 일

### 이미지 정리 워크플로 켜기

- [ ] 저장소 시크릿 `VERCEL_TOKEN` 추가 (Settings → Secrets and variables → Actions). 프로젝트가 속한 팀(`tjruds-projects`) 범위 토큰이어야 합니다. 다른 계정 토큰이면 403이 납니다.
- [ ] 브랜치 `claude/eager-mccarthy-0779se`를 main에 머지. 예약 워크플로는 기본 브랜치에 있어야 실행됩니다.
- [ ] 머지 후 Actions 탭에서 dry run으로 한 번 수동 실행해 토큰과 목록 출력을 확인.

확인하지 못한 것:

- 이미지를 지우면 그 이미지를 쓰던 예전 배포가 깨지는지. 문서에 설명이 없고, 지금까지 지운 이미지는 모두 이미 지워진 배포의 것이었습니다.
- 롤백했을 때 프로젝트의 `targets.production`이 롤백된 배포를 가리키는지. 그래서 최근 프로덕션 배포 3개의 이미지를 함께 남깁니다.

워크플로가 켜지기 전에는 이미지가 계속 쌓입니다. 배포가 50번 가까이 쌓이기 전에 README의 수동 정리 방법으로 지우세요.

### 다음 작업 (아직 시작 안 함)

- [ ] **해석기 스키마 크기 한도**: 부품이 늘면 해석기에 넘기는 스키마가 한도를 넘습니다. 요청마다 관련 부품만 골라 넘기도록 바꿉니다.
- [ ] **좁은 플랫폼 얇은 벽 경고**: 좁은 플랫폼에서 벽이 얇아지는 경우 경고를 냅니다.
- [ ] **Next.js 16.4.6 보안 업데이트**: `frontend/package.json`은 지금 `16.4.3`입니다.

## 작업할 때 참고

- **Vercel 식별자**: 프로젝트 `petlab`(`prj_2WcqW3Myk8s6Xk9yeod28lEvzceE`), 팀 `tjruds-projects`(`team_nmCA4QczfMIsWP8pDire2w6E`).
- **컨테이너 저장소 API** (`api.vercel.com`, 모든 요청에 `teamId`와 `projectId` 쿼리 필요)
  - 목록: `GET /v1/vcr/repository/backend/images` — 기본 50개, `limit` 최대 100, 다음 페이지는 응답의 `nextCursor`를 `cursor`로 넘깁니다.
  - 삭제: `DELETE /v1/vcr/repository/backend/images/{imageId}` — 202를 돌려주고 목록에서 바로 사라집니다. 되돌릴 수 없습니다.
  - 이미지 태그는 커밋 SHA 앞 12자리입니다. 같은 내용의 이미지는 태그가 여러 개 붙습니다.
  - 지금 프로덕션 배포는 `GET /v9/projects/{projectId}`의 `targets.production`에서 읽습니다.
- **클라우드 세션에서 Vercel API 쓰기**: 환경의 `api.vercel.com` 네트워크 비밀에 팀 범위 토큰을 넣어 두면 프록시가 인증 헤더를 넣습니다. `curl`에는 아무 Bearer 값이나 주면 됩니다. 토큰 값은 출력하거나 저장소에 넣지 않습니다.
- **재배포**: 실패한 배포를 그대로 다시 배포하면 됩니다(Vercel MCP `create_deployment`에 `deploymentId`, `target: production`, `forceNew: 1`). 빌드는 3~4분 걸립니다.
- **배포 확인 순서**: 배포 READY → 별칭 `petlab-sage.vercel.app`이 새 배포를 가리키는지 → `/` 와 `/api/health` 200 → 런타임 오류 없음.
