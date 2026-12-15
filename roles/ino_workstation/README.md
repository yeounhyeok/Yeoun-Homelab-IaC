# ino 전용 운영 절차

기본 인벤토리와 `site.yml`에 포함하지 않습니다. 저장소 루트에서 전용 인벤토리와 `-l ino`를 함께 사용합니다. `collections/requirements.yml`의 `ansible.posix`와 기존 Ansible Vault 암호가 필요합니다. `host_vars/ino.yml`에는 승인된 주소, 호스트 이름, 기존 로그인 이름, 검증된 SSH 호스트 키와 관리자 공개키, SSH 옵션 및 기능 플래그를 암호화해 보관합니다. 개인키와 OAuth 설정은 저장하지 않습니다.

```bash
ansible-playbook -i inventory-ino.ini playbooks/ino.yml -l ino --check
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino --check
ansible-playbook -i inventory-ino.ini playbooks/ino_drive.yml -l ino --check -e drive_mount=true
```

- 계정: 호스트 키를 별도 경로로 검증한 후 진행합니다. 컨트롤러 SSH 별칭과 `yeoun` 계정만 관리합니다. 해당 계정의 `authorized_keys`는 지정한 개인용 공개키로 대체하며, 비밀번호 없이 sudo를 실행할 수 있습니다. 기존 로그인이나 디스크, 호스트 이름은 변경하지 않습니다.
- 연구: [별도 플레이북](../ino_research/README.md)에서 `~/ino-research`만 관리합니다. GPU 작업이나 미확인 세션이 있으면 중단합니다. 본인 소유로 확인한 세션만 실행 시점에 `ino_research_confirmed_sessions` 또는 동일한 형식의 `drive_confirmed_sessions`로 전달합니다. 예외를 저장하지 않습니다.
- Drive: 최초 설치는 `drive_mount` 없이 도구만 준비합니다. 전용 Desktop OAuth 앱의 JSON을 SSH 터널을 사용하는 `~/ino-drive/drive connect`의 표준 입력으로만 전달합니다. 기존 인증은 다시 만들지 않습니다. `drive.file` 권한과 `VILAB` 시작 폴더는 구분됩니다. 시작 폴더가 OAuth 권한 자체를 제한하지는 않으며, 호스트 관리자는 로컬 인증 파일에 접근할 수 있습니다.
- 인증 후 `drive_mount=true`로 `ino-vilab.service`와 linger를 관리합니다. `~/VILAB`은 전용 FUSE 마운트이며 쓰기 캐시는 `~/ino-drive/mount-cache`에 둡니다. 실행 중인 마운트를 강제로 재시작하지 않습니다.

변경 예정 항목을 확인한 뒤 승인된 플레이북에서만 `--check`를 제거합니다. 재실행 시 `changed=0`을 확인합니다. 점검 모드에서는 패키지 설치, CUDA 연산 및 서비스 시작을 수행하지 않습니다.
