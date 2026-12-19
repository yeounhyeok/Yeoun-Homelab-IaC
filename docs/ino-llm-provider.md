# ino-llm-provider · Qwen4와 Muse Glimmer 공용 서버 + chat.yeoun.org

hsshin 의 Qwen4-35B-A3B(UD-IQ2_XS) 모델을 **그대로** 두고, 같은 서버를 Open WebUI(`chat.yeoun.org`), OpenCode(macbook),
`qwen` CLI 가 함께 쓴다. 학습과 VRAM 이 충돌하지 않도록 평소엔 GPU 를 쓰지 않는다.

```
브라우저 → CF → n4000 NPM(53) → n4200:8085 Open WebUI 0.14 ──┐
OpenCode(macbook) → bridge:18431 → ino oc.sock ───────────────┤
                                                              ▼
                              ino <tailnet-ip>:8888  hs-llama-ui.socket (systemd-socket-proxyd, 10분 유휴 종료)
                                                              ▼
                              127.0.0.1:8080  qwen4.service = qwen4_gate.py   (GPU 0, 항상 응답: /health /v1/models)
                                                              ▼ 추론 요청 시에만, 여유 VRAM ≥ QWEN4_NEED_MIB(15800) 확인 후
                              llama-server (Qwen4 또는 Muse, -c 131072 -np 1)   ← 유휴 5분 또는 외부 GPU 점유 시 종료
```

## 코드가 있는 곳 (IaC 가 관리하는 것)
| 대상 | 정본 | 적용 |
| :-- | :-- | :-- |
| 게이트·CLI·유닛 | private repo `yeounhyeok/ino-llm-provider` | `playbooks/ino_llm_provider.yml` (소스 경로 `provider_src`) |
| 공용 그룹 `labshare`, `/srv/shared`, 홈 ACL, `fuse.conf` | `playbooks/ino_shared.yml` | `ino_drive`/`ino_research` 보다 먼저 |
| VILAB 마운트 `--allow-other --gid=1003` | `playbooks/files/ino-vilab.service`, `ino_vilab.yml` | `ino_drive.yml -e drive_mount=true` |
| 드라이브 가드(그룹 비트 허용) | `playbooks/files/ino-drive.py` | `ino_drive.yml` |
| NPM 53 `/ws/` 웹소켓 + 긴 타임아웃 | `compose/n4000/nginx-proxy-manager/advanced/53-chat.conf` | `playbooks/npm_advanced_config.yml` |
| Open WebUI 이미지 `v0.14.0` | `compose/n4200/open-webui/docker-compose.yml` | `compose_sync.yml` |

## 공용 디렉터리

- 관리 서버의 소스는 `~/work/ino-llm-provider`에 있다. ino의 실행 파일, 설정, 로그, 벤치마크와 Muse 모델은 `~/ino-llm-provider`에 모은다.
- `playbooks/ino_llm_provider.yml`은 기존 `~/qwen4` 디렉터리와 호환 링크를 한 번에 교환한다. 파일과 권한을 그대로 유지하며, 양쪽에 실제 디렉터리가 있으면 중단한다. `--tags provider_layout`으로 경로만 먼저 이전할 수 있다.
- 기존 명령 `qwen4`와 `qwen4.service`, `/srv/shared/qwen4.hold` 및 모델 ID는 유지한다. `playbooks/ino_qwen4.yml`도 같은 플레이북을 호출한다.

## IaC 밖에 두는 것 (의도)
- **Open WebUI 앱 설정은 `webui.db` 안**에 있다: 연결(`openai.api_base_urls[2]=http://<ino-tailnet-ip>:8888/v1`),
  모델 `Qwen4 35B-A3B` 이름·`model_controls`(추론 끄기/낮음/높음/최대 = `enable_thinking=false` / `reasoning_effort=low|high|xhigh`),
  일반 사용자(role user)에게 Qwen4 만 노출 + 기본 모델 고정, `ENABLE_SIGNUP=false`.
  재구축 시 UI(Admin → Settings → Connections / Models)로 다시 설정한다.
- **Authentik forward-auth 는 `chat.yeoun.org` 에서 제거**했다(Open WebUI 자체 로그인). NPM 에서 Access List/Authentik 를 다시 붙이지 말 것.
- 개인용 `~/ino-chat/{oc-server.py,qwen}`, macbook `bridge.py`/`opencode.jsonc` 는 SSH 직접 관리(사본: gate repo `extras/`).
- hsshin 의 `run-qwen4.sh`·모델·llama.cpp 는 수정하지 않는다. **hsshin 이 직접 8080 에 llama-server 를 띄우면 게이트와 포트·VRAM 이 충돌**한다.

## Muse Glimmer 1.5 30B (2026-12-19)

- `playbooks/ino_llm_provider.yml`에서 `--tags muse_prepare`를 쓰면 [UD-Q4_K_XL](https://huggingface.co/unsloth/Muse-Glimmer-1.5-30B-GGUF) 파일만 전용 디렉터리에 준비한다. 리비전과 SHA-256을 고정한다. 운영 서버는 이 단계에서 재시작하지 않는다.
- 게이트 저장소의 `bench/muse_bench.py`로 GPU 사용, 131,072토큰 단일 슬롯 및 처리량을 확인하고 전체 플레이북을 적용한다. `gate.env`의 Qwen4 설정은 유지한다. `-e muse_enabled=false`로 Muse만 비활성화한다. 유휴 상태에서 적용한다.
- 기존 OpenAI 호환 연결은 자동 검색을 사용한다. `/v1/models`에 기존 Qwen4와 `muse-glimmer-1.5-30b`가 함께 나타난다. 로딩과 전환은 추론 요청 때만 한다. 다른 모델 응답 도중 전환은 503으로 보류한다.
- Open WebUI에서는 모델 ID 그대로 `Muse Glimmer 1.5 30B`를 한 번 등록한다. 텍스트 전용, 추론 단계 low / medium / high / xhigh, 기본 medium. 관리자 전용으로 두고 일반 사용자의 Qwen4 권한과 기본 모델을 유지한다. 앱 설정과 대화 DB는 별도 관리한다.

## 학습과 함께 쓰기
- 학습은 `qwen4 run -- <명령>` 으로 시작 (서버를 내리고 VRAM 이 빌 때까지 기다린 뒤 실행, 끝나면 자동 해제).
- 수동으로 점유할 땐 `touch /srv/shared/qwen4.hold` (채팅은 503), 끝나면 삭제.
- 서버가 깨어 있는 순간 `run` 없이 학습을 시작하면 게이트가 4~6초 내 비우는 사이 학습이 OOM 날 수 있다.
- 학습이 GPU 를 쓰는 중 채팅 요청 → 503 `gate_refused`. 유휴에서 첫 응답은 모델 로딩 때문에 약 50초.

## 운영 메모
- 상태: `qwen4 status`, `curl 127.0.0.1:8080/gate/status`, 로그 `qwen4 log`.
- 유휴 시간: `qwen4 idle <초>` (`~/ino-llm-provider/gate.env` 의 `QWEN4_IDLE`).
- 배포 순서(재구축): `ino_shared` → `ino_llm_provider` → (`ino_drive`) → NPM `npm_advanced_config`.
- 새 NPM 호스트에서 websocket 이 필요하면 "Websockets Support" 체크만으로는 부족할 수 있다. `location` 안에서
  `proxy_set_header` 를 쓰면 server 수준 Upgrade 헤더가 상속되지 않으니 `53-chat.conf` 의 `/ws/` 블록을 참고.
