# mytftp - Python TFTP Client

소켓 API(UDP)와 파이썬만으로 구현한 TFTP 클라이언트입니다. (RFC 1350, tftpd-hpa 서버 대상)

## 사용법

```
$ python3 mytftp.py host [-p port] [get|put] filename
```

```
python3 mytftp.py 203.250.133.88 get tftp.conf         # 다운로드
cat tftp.conf                                          # 받은 내용 확인
python3 mytftp.py 203.250.133.88 put tftp.txt          # 업로드
python3 mytftp.py 203.250.133.88 get nothing.txt       # File not found
python3 mytftp.py 203.250.133.88 put tftp.txt          # 같은 파일 다시 업로드 (File already exists)
python3 mytftp.py genie.pcu.ac.kr get tftp.conf        # 도메인 이름으로 실행
python3 mytftp.py 203.250.133.88 -p 9988 put tftp.txt  # 포트 옵션 (서버 포트를 지정할 때)
python3 mytftp.py 203.250.133.88 -p 9 get tftp.conf    # 서버 무응답 처리 (재전송 5회 후 종료)
```

> 위 예시의 파일 이름과 포트 번호는 서버 설정에 따라 다를 수 있습니다.
> `File already exists`는 서버가 이미 있는 파일의 업로드를 거부하는 설정일 때 나타납니다.

- `host`: 도메인네임 또는 IP 주소
- `-p port`: 서버 포트 (기본값 69)
- `get`: 서버에서 파일 다운로드 / `put`: 서버로 파일 업로드

## 구현 기능

- 파일 다운로드(get) / 업로드(put), octet 모드 (바이너리 파일 지원)
- 도메인네임·IP 주소 지정, 포트 옵션(`-p`)
- RRQ/WRQ/DATA/ACK 무응답 시 타임아웃(1초) 후 최대 5회 재전송
- 서버 ERROR 처리: `File not found`, `File already exists` 등 에러 메시지 출력
- 서버가 새로 할당한 포트(TID) 추적, 다른 TID 패킷은 ERROR 5로 응답
- 중복 DATA/ACK 처리, 파일 크기가 512바이트의 배수일 때 0바이트 마지막 블록 전송
- 실패한 다운로드의 불완전한 파일 자동 삭제

## 구조 (tftp2026.py 기반)

| 함수 | 역할 |
|---|---|
| `do_download()` | RRQ 전송 → DATA 수신/ACK 전송 반복 |
| `do_upload()` | WRQ 전송 → ACK(0) 수신 → DATA 전송/ACK 수신 반복 |
| `receive_message()` | 수신 + 타임아웃 시 재전송 + TID 검사 |
| `__main__` | 명령행 인자 처리 후 get/put 분기 |
