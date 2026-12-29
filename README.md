# SiHAS BCM-300 for Home Assistant

시하스 BCM-300으로 린나이 RBMC-28의 난방과 온수를 제어하는 Home Assistant 통합입니다. [SiHAS Canary](https://github.com/cmsong-shina/sihas-canary)를 기반으로 만들었습니다.

**2.0.0부터 BCM-300만 지원합니다.** 다른 시하스 모델도 사용한다면 여러 모델을 지원하는 기존 버전을 유지하세요.

## 기존 사용자의 업데이트

1. Home Assistant 2025.2.0 이상에서 이 저장소의 최신 버전을 설치하세요. HACS로 설치했다면 이 저장소에서 다시 다운로드하세요. 수동 설치라면 `config/custom_components/sihas` 폴더를 이 저장소의 [sihas 폴더](custom_components/sihas)로 교체하세요.
2. Home Assistant를 한 번 다시 시작하세요. 기존 BCM-300 등록은 그대로 두세요.

기존 `sihas` 도메인과 난방·온수 엔티티의 고유 ID를 유지합니다. 예전에 수동으로 등록한 장치도 저장된 MAC 주소를 이용해 찾습니다.

## IP 주소가 바뀌었을 때

Home Assistant가 DHCP 또는 mDNS(Zeroconf)로 새 주소를 발견하면 해당 주소에서 장치 정보를 읽습니다. BCM-300이고 MAC 주소가 일치하면 연결 주소를 저장하고 해당 항목만 다시 불러옵니다. 공유기의 IP 할당 설정은 그대로 유지됩니다.

자동 발견이 되지 않으면 다음과 같이 변경하세요.

1. 공유기의 연결 장치 목록에서 BCM-300의 현재 IPv4 주소를 확인하세요.
2. **설정 → 기기 및 서비스 → SiHAS BCM-300**에서 해당 등록 항목의 **⋮ → 재구성**을 여세요.
3. 새 IPv4 주소를 입력하고 제출하세요. 이전 IP에 연결할 수 없어도 됩니다. 새 주소에서 응답이 없거나 MAC 주소가 다르면 기존 설정을 유지합니다.

DHCP와 mDNS 알림이 Home Assistant에 전달되지 않는 네트워크에서는 직접 주소를 입력해야 합니다.

## 처음 설치할 때

HACS의 사용자 지정 저장소에 이 저장소를 통합 구성요소로 추가해 설치하거나, 위의 수동 설치 방법을 사용하세요. BCM-300의 Modbus 통신을 활성화하고 Home Assistant에서 장치의 UDP 502 포트로 통신할 수 있는지 확인하세요.

**설정 → 기기 및 서비스 → 통합 구성요소 추가 → SiHAS BCM-300**에서 IPv4 주소와 이름을 입력합니다. 자동으로 발견된 경우에는 이름만 입력하면 됩니다.

## 제어 항목

| 엔티티 | 기능 |
| --- | --- |
| 난방 (`climate`) | 일반 난방 `auto`, 예약 `heat`, 외출 `fan_only`, 끄기 `off` |
| 온수 (`select`) | 저온, 중온, 고온 |

목표 온도는 현재 보일러의 실내·온돌 모드에 맞춰 설정합니다. 두 엔티티는 5초마다 읽은 상태를 공유합니다.

## 테스트

Python 3.14의 가상 환경에서 실행합니다. 테스트는 장치 응답을 모의하므로 실제 보일러가 필요하지 않습니다.

```bash
python -m pip install -r requirements-test.txt
python -m pytest -q
```
