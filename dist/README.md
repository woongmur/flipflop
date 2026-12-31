# dist — 미리 빌드한 산출물

윈도우 등 빌드 환경이 없을 때 바로 받아 쓰라고 올려둔 바이너리입니다.
소스가 바뀌면 `sudo os/build.sh mobile` 로 다시 빌드해 갱신합니다.

## flipflop-mobile-arm64.tar.xz
안드로이드(Termux, 루팅 불필요) 용 FLIPFLOP rootfs.

설치/실행:
```sh
# PC(윈도우)에서 폰으로: adb 로 전송
adb push flipflop-mobile-arm64.tar.xz /sdcard/Download/
adb push os/termux.sh              /sdcard/Download/

# 폰 Termux 에서:
termux-setup-storage
cp ~/storage/shared/Download/flipflop-mobile-arm64.tar.xz ~
cp ~/storage/shared/Download/termux.sh ~
bash termux.sh flipflop-mobile-arm64.tar.xz   # 최초 1회 설치
bash termux.sh                                 # 실행 → 뜨는 주소를 브라우저로
```

무결성 확인: `sha256sum -c flipflop-mobile-arm64.tar.xz.sha256`
