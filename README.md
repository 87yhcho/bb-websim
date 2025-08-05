# Blackbox Web Simulator

Blackbox 시리얼 프로토콜용 웹 기반 시뮬레이터입니다.

## 주요 기능

- 🌐 **웹 인터페이스**: 직관적인 웹 UI를 통한 시뮬레이터 제어
- 🔄 **시리얼 포트 자동 감지**: USB 시리얼 어댑터와 시스템 시리얼 포트를 자동으로 감지
- 📡 **실시간 포트 스캔**: 웹에서 포트 목록 재스캔 및 자동 선택
- 📊 **실시간 데이터 시뮬레이션**: GPS, 센서 데이터 실시간 생성 및 전송
- 🔧 **동적 설정**: 포트, 보레이트, 디바이스 ID, 모드 등 실시간 변경
- 📈 **상태 모니터링**: 연결 상태, 마지막 송수신 시간 실시간 표시

## 시스템 요구사항

- Python 3.9+
- Flask
- pyserial
- Ubuntu 24.04 LTS (권장)

## 설치 및 실행

### 1. 로컬 실행
```bash
pip install flask pyserial
python3 app.py
```

### 2. Docker 실행
```bash
docker-compose up -d
```

### 3. 웹 인터페이스 접속
```
http://localhost:8080
```

## 사용법

### 시리얼 설정
1. **🔍 포트 스캔**: 연결된 시리얼 포트를 실시간으로 재스캔
2. **🔄 자동 선택**: 가장 적합한 포트를 자동으로 선택 (USB 우선)
3. **포트 선택**: 드롭다운에서 원하는 포트 수동 선택
4. **보레이트**: 기본값 38400 (변경 가능)
5. **디바이스 ID**: 블랙박스 디바이스 식별자

### 동작 모드
- **요청-응답 (slave)**: 마스터의 요청에 응답하는 모드
- **주기 송신 (push)**: 주기적으로 데이터를 전송하는 모드

### 데이터 값 설정
웹 인터페이스에서 다음 값들을 실시간으로 조정 가능:
- **GPS**: latitude, longitude, speed
- **자세**: roll, pitch
- **환경**: temperature, humidity
- **센서**: smoke, tvoc
- **상태**: status, net_opt, battery
- **예비**: spareA, spareB, spareC

## 시리얼 포트 자동 감지

### 포트 우선순위
1. **🔗 USB 시리얼 포트** (예: /dev/ttyUSB0, /dev/ttyACM0)
2. **🔌 시스템 시리얼 포트** (예: /dev/ttyS0)
3. **❓ 기타 포트**

### 웹 인터페이스 기능
- **실시간 포트 표시**: 포트 타입, 제조사, 상태 아이콘 표시
- **포트 스캔 버튼**: 새로운 USB 장치 감지
- **자동 선택 버튼**: 최적 포트 원클릭 선택
- **상태 알림**: 성공/실패 토스트 메시지

## API 엔드포인트

- `GET /`: 메인 웹 인터페이스
- `POST /config`: 시리얼 설정 업데이트
- `POST /values`: 데이터 값 업데이트
- `POST /control`: 시스템 제어 (재시작)
- `GET /status`: JSON 상태 정보
- `POST /scan-ports`: 포트 재스캔
- `POST /auto-select-port`: 자동 포트 선택

## 프로토콜

Blackbox 시리얼 프로토콜:
- **보레이트**: 38400 bps (기본값)
- **프레임 포맷**: 8N1 (8 data bits, No parity, 1 stop bit)
- **CRC**: CRC-16/MODBUS
- **타임존**: UTC
- **데이터 길이**: 53 bytes

## Docker 배포

### docker-compose.yml
```yaml
services:
  bb-websim:
    build: .
    container_name: bb-websim
    ports:
      - "8080:8080"
    privileged: true
    devices:
      - /dev:/dev
    restart: always
```

## 개발

### 로컬 개발 환경
```bash
# 의존성 설치
pip install -r requirements.txt

# 개발 서버 실행
python3 app.py

# 포트 테스트
python3 -c "from port_manager import SerialPortManager; pm = SerialPortManager(); pm.scan_ports(); pm.print_port_list()"
```

### 빌드 및 배포
```bash
# Docker 이미지 빌드
docker build -t bb-websim .

# 컨테이너 실행
docker run -d -p 8080:8080 --privileged --device /dev:/dev bb-websim
```

## 문제 해결

### 포트 권한 오류
```bash
sudo chmod a+rw /dev/ttyUSB0
# 또는
sudo usermod -a -G dialout $USER
```

### Flask 개발 서버
운영 환경에서는 Gunicorn 등의 WSGI 서버 사용을 권장합니다.

### 포트가 감지되지 않을 때
1. USB 케이블 연결 확인
2. 드라이버 설치 확인 (`lsusb` 명령으로 확인)
3. 권한 설정 확인
4. 웹에서 "🔍 포트 스캔" 버튼 클릭