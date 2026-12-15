# ino 연구 환경 (yeoun 전용)

`playbooks/ino.yml` 계정 설정 이후에만 별도로 실행합니다. 기본 인벤토리나 `site.yml`에는 연결하지 않습니다.

```bash
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino --check --diff
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino
```

최초 check는 사전 검사와 디렉터리 생성 예정만 표시합니다. 실제 실행은 패키지 일관성과 CUDA 연산까지 확인합니다. 재실행 시 `changed=0`을 확인합니다. 다른 계정 세션이나 GPU 연산이 있으면 중단합니다. 작업자 본인의 세션으로 명시 확인한 경우에만 `ino_research_confirmed_sessions`에 해당 부팅 ID 파일의 SHA256 앞 12자리, 세션 ID, TimestampMonotonic을 `:`로 연결한 문자열 목록을 일회성 extra vars로 지정합니다. 관리 세션도 포함하며 인벤토리에 저장하지 않습니다.

```bash
ssh ino
cd ~/ino-research
source .venv/bin/activate
./uv --version
python check_cuda.py
```

`uv`와 Python 3.12, 캐시 및 가상환경은 해당 경로로 격리하며, `.venv`의 `sitecustomize.py`로 `allow_fp16/bf16_reduced_precision_reduction`을 기본 비활성화합니다. 시스템 Python, 드라이버, 부팅 설정, GPU 모듈, 다른 계정, Docker, W&B는 관리하지 않습니다. CUDA 12.8은 PyTorch 런타임이며 시스템 nvcc는 설치하지 않습니다. 잠금 갱신 시 `files/`에서 `requirements.lock` 헤더의 명령을 실행하고 공식 PyTorch wheel URL·해시를 대조합니다. 연산 확인은 학습 실험이나 성능 벤치마크가 아닙니다.
