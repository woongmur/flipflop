# 자기 업데이트 (리빌드 없이)

USB를 다시 굽지 않고 기기 위에서 최신 코드로 갱신합니다. 코드는
`/opt/flipflop/flipflop` 패키지로 설치돼 있고, 업데이터는 git으로 브랜치를
받아 **임포트 검증 → 원자적 교체 → 배포 커밋 기록 → 서비스 재시작**을 합니다.

## 쓰는 법

- **Device(기기)**: 도구 → **업데이트** → 있으면 "지금 업데이트".
- **데스크탑 대시보드**: 도구 → **업데이트 확인 / 업데이트 적용**.
- **TUI/셸**: `flipflop update` (확인), `flipflop update apply` (설치).
- **CLI**: `flipflop update check|apply|auto`.

## 자동 업데이트

매일 도는 `flipflop-update.timer`가 확인합니다. 기본은 **확인만**(결과는
`journalctl -u flipflop-update`). 자동 설치까지 원하면 설정에서 `AUTO=1`.

## 설정 — `/etc/flipflop/update.conf`

```
REPO=https://github.com/woongmur/flipflop.git
BRANCH=claude/hopeful-newton-i0zc7n
AUTO=0            # 1이면 타이머가 설치까지
```

- **비공개 저장소**: GitHub 토큰을 `/etc/flipflop/token`에 넣고 `chmod 600`
  (또는 환경변수 `FLIPFLOP_TOKEN`). 공개 저장소면 토큰 불필요.
- 설치는 `.src`(얕은 체크아웃)에서 받아 새 코드가 **임포트에 성공할 때만**
  적용합니다. 실패하면 기존 코드를 그대로 두고 오류만 보고합니다.
- 적용 후 **콘솔·대시보드를 다시 열면** 새 코드가 반영됩니다(실행 중이던
  프로세스는 메모리의 옛 코드를 계속 씀).
