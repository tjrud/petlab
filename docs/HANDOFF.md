# 작업 인계

다음 세션이 이어서 할 수 있도록 지금 상태와 남은 일을 적어 둡니다. 일이 끝나면 해당 항목을 지우거나 고쳐 주세요.

마지막 확인: 2026-12-23

## 지금 상태

- **프로덕션**: https://petlab-sage.vercel.app 은 main 최신 커밋의 배포로 동작합니다.
  - main에 머지하면 문서만 바뀌어도 프로덕션 배포가 새로 만들어지고, 백엔드 이미지가 하나 늘어납니다.
  - 지금 배포는 Vercel 프로젝트의 `targets.production`(`GET /v9/projects/{projectId}`)으로 확인합니다.
- **컨테이너 저장소 `backend`**: 2026-12-21 기준 이미지가 한 자릿수입니다(한도 50개). 지금 개수는 정리 스크립트를 dry run으로 실행하면 나옵니다.
- **이미지 정리 워크플로**: main에 있고 GitHub Actions에 등록됐습니다(PR #42). 저장소 시크릿 `VERCEL_TOKEN`이 없어서 아직 동작하지 않습니다(아래 남은 일).
- **저장소 공개 범위**: 공개(public)입니다. 비공개로 바꾸기로 했지만 아직 바꾸지 않았습니다(아래 남은 일).

## 한 일

### 2026-11-27 ~ 28: #41 프로덕션 배포 마무리

1. **실패 원인 확인**: 빌드는 성공했지만 컨테이너 저장소가 이미지 50개로 가득 차 푸시가 거부됐습니다. 배포를 지워도 이미지는 지워지지 않았습니다.
2. **이미지 정리**: 50개 중 당시 프로덕션 이미지(`bd94114c460a`)만 남기고 49개를 지웠습니다.
3. **재배포**: 실패한 배포를 다시 배포해 READY가 됐고, 별칭이 새 배포로 옮겨졌습니다.
4. **재발 방지**: Vercel에 보존 정책이 없어 정리 워크플로를 만들었습니다.

### 2026-12-21: 정리 워크플로 보강과 main 머지

1. **검토 후 보강**: 롤백 대상 이미지 보호, 일시적 오류 재시도, 단위 테스트를 넣었습니다.
2. **구조 정리**: 설정, Vercel API, 선택 규칙, 실행으로 나눴습니다. 전후 출력이 같은지 확인했습니다.
3. **main 머지**: PR #42로 머지했고, 머지로 만들어진 프로덕션 배포가 정상인지 확인했습니다.

### 2026-12-23: 프론트엔드 보안 업데이트

- Next.js와 `eslint-config-next`를 `16.4.3`에서 `16.4.6`으로 올렸습니다. 16 계열 최신(`16.5.x`)으로는 올리지 않았습니다.
- `npm audit fix`로 `cross-spawn`(critical, Windows 한정)과 `semver`(moderate)를 고쳤습니다. `npm audit` 결과 0건입니다.
- 타입 검사, 린트, 빌드를 통과했습니다. e2e 테스트는 실행하지 않았습니다.

### 정리 워크플로 요약

- 파일: `.github/workflows/prune-vcr-images.yml`, `.github/scripts/prune_vcr_images.py`, `.github/scripts/test_prune_vcr_images.py`
- 남기는 것: 최근 10개, 지금 프로덕션 이미지, 최근 프로덕션 배포 3개(롤백 대상)의 이미지.
- 확인한 것: 실제 저장소 대상 dry run, 단위 테스트(선택 규칙, 재시도·오류 처리, 페이지 넘김).
- 확인하지 못한 것: GitHub Actions에서의 실행. 시크릿이 없어 아직 한 번도 성공한 적이 없습니다.
- 운영 설명은 README의 "컨테이너 이미지 정리" 절에 있습니다.

## 남은 일

### 이미지 정리 워크플로 켜기

- [ ] 저장소 시크릿 `VERCEL_TOKEN` 추가 (Settings → Secrets and variables → Actions). 프로젝트가 속한 팀(`tjruds-projects`) 범위 토큰이어야 합니다. 다른 계정 토큰이면 403이 납니다.
- [ ] 시크릿을 넣은 뒤 Actions 탭에서 dry run으로 한 번 수동 실행해 토큰과 목록 출력을 확인.

시크릿을 넣기 전에는 예약 실행(매일 03:17 KST)이 실패하고 실패 알림이 옵니다.

확인하지 못한 것:

- 이미지를 지우면 그 이미지를 쓰던 예전 배포가 깨지는지. 문서에 설명이 없고, 지금까지 지운 이미지는 모두 이미 지워진 배포의 것이었습니다.
- 롤백했을 때 프로젝트의 `targets.production`이 롤백된 배포를 가리키는지. 그래서 최근 프로덕션 배포 3개의 이미지를 함께 남깁니다.

워크플로가 켜지기 전에는 이미지가 계속 쌓입니다. 배포가 50번 가까이 쌓이기 전에 README의 수동 정리 방법으로 지우세요.

### 저장소 비공개 전환

- [ ] GitHub 저장소 Settings → Danger Zone → Change repository visibility → Change to private. 클라우드 세션에서는 저장소 설정을 바꿀 수 없어서 직접 해야 합니다.
- [ ] 전환 후 main 배포가 되는지 확인. Hobby 플랜에서 비공개 저장소는 커밋 작성자가 Vercel 계정 소유자가 아니면 배포가 막힐 수 있습니다(문서로 확인하지 못함). 작업 브랜치 커밋은 작성자가 Claude라서 프리뷰 배포가 막힐 수 있습니다.

별·포크·워처가 0이고 GitHub Pages가 없어 전환으로 잃는 것은 없습니다(2026-12-21 확인).

### 다음 작업 (아직 시작 안 함)

- [ ] **해석기 스키마 크기 한도**: 부품이 늘면 해석기에 넘기는 스키마가 한도를 넘습니다. 요청마다 관련 부품만 골라 넘기도록 바꿉니다.
- [ ] **좁은 플랫폼 얇은 벽 경고**: 좁은 플랫폼에서 벽이 얇아지는 경우 경고를 냅니다.

## 작업할 때 참고

- **Vercel 식별자**: 프로젝트 `petlab`(`prj_2WcqW3Myk8s6Xk9yeod28lEvzceE`), 팀 `tjruds-projects`(`team_nmCA4QczfMIsWP8pDire2w6E`).
- **컨테이너 저장소 API** (`api.vercel.com`, 모든 요청에 `teamId`와 `projectId` 쿼리 필요)
  - 목록: `GET /v1/vcr/repository/backend/images` — 기본 50개, `limit` 최대 100, 다음 페이지는 응답의 `nextCursor`를 `cursor`로 넘깁니다.
  - 삭제: `DELETE /v1/vcr/repository/backend/images/{imageId}` — 202를 돌려주고 목록에서 바로 사라집니다. 되돌릴 수 없습니다.
  - 이미지 태그는 커밋 SHA 앞 12자리입니다. 같은 내용의 이미지는 태그가 여러 개 붙습니다.
  - 지금 프로덕션 배포는 `GET /v9/projects/{projectId}`의 `targets.production`에서 읽습니다.
- **클라우드 세션에서 Vercel API 쓰기**: 환경의 `api.vercel.com` 네트워크 비밀에 팀 범위 토큰을 넣어 두면 프록시가 인증 헤더를 넣습니다. `curl`에는 아무 Bearer 값이나 주면 됩니다. 토큰 값은 출력하거나 저장소에 넣지 않습니다.
- **재배포**: 실패한 배포를 그대로 다시 배포하면 됩니다(Vercel MCP `create_deployment`에 `deploymentId`, `target: production`, `forceNew: 1`). 빌드는 3~4분 걸립니다.
- **main 머지**: PR을 만들어 스쿼시 머지합니다. 머지하면 프로덕션 배포가 자동으로 시작되므로 아래 순서로 확인합니다.
- **정리 스크립트 dry run**: `VERCEL_TOKEN`, `VERCEL_TEAM_ID`, `VERCEL_PROJECT_ID`, `DRY_RUN=true`를 주고 `python3 .github/scripts/prune_vcr_images.py`를 실행하면 지금 이미지 목록과 남길·지울 것이 나옵니다.
- **배포 확인 순서**: 배포 READY → 별칭 `petlab-sage.vercel.app`이 새 배포를 가리키는지 → `/` 와 `/api/health` 200 → 런타임 오류 없음.
