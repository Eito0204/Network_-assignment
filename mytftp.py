#!/usr/bin/python3
# 네트워크프로그래밍 기말과제: TFTP 클라이언트 (RFC 1350)
#
# 사용법:
#   $ python3 mytftp.py host [-p port] [get|put] filename
#
# 예:
#   python3 mytftp.py 203.250.133.88 get tftp.conf         # 다운로드
#   cat tftp.conf                                          # 받은 내용 확인
#   python3 mytftp.py 203.250.133.88 put tftp.txt          # 업로드
#   python3 mytftp.py 203.250.133.88 get nothing.txt       # File not found
#   python3 mytftp.py 203.250.133.88 put tftp.txt          # 같은 파일 다시 업로드 (File already exists)
#   python3 mytftp.py genie.pcu.ac.kr get tftp.conf        # 도메인 이름으로 실행
#   python3 mytftp.py 203.250.133.88 -p 9988 put tftp.txt  # 포트 옵션 (서버 포트를 지정할 때)
#   python3 mytftp.py 203.250.133.88 -p 9 get tftp.conf    # 서버 무응답 처리 (재전송 5회 후 종료)
#
# 참고: 파일 이름(tftp.conf 등)과 포트 번호는 서버 설정에 따라 다를 수 있습니다.

import os
import sys
import socket
import argparse
from struct import pack

DEFAULT_PORT = 69
BLOCK_SIZE = 512
DEFAULT_TRANSFER_MODE = 'octet'   # 바이너리 파일도 깨지지 않도록 octet 사용
TIMEOUT = 1.0                     # 응답 대기 시간(초)
MAX_TRY = 5                       # 최대 재전송 횟수

OPCODE = {'RRQ': 1, 'WRQ': 2, 'DATA': 3, 'ACK': 4, 'ERROR': 5}
ERROR_CODE = {
    0: "Not defined, see error message (if any).",
    1: "File not found.",
    2: "Access violation.",
    3: "Disk full or allocation exceeded.",
    4: "Illegal TFTP operation.",
    5: "Unknown transfer ID.",
    6: "File already exists.",
    7: "No such user.",
}


##################################################
# 패킷 생성 / 전송 함수
##################################################
def send_request(sock, opcode, filename, mode, addr):
    """RRQ / WRQ: | opcode(2) | filename | 0 | mode | 0 |"""
    msg = pack('>H', opcode) + filename.encode('utf-8') + b'\x00' \
        + mode.encode('utf-8') + b'\x00'
    sock.sendto(msg, addr)
    return msg


def send_ack(sock, block, addr):
    """ACK: | opcode(2) | block#(2) |"""
    msg = pack('>HH', OPCODE['ACK'], block)
    sock.sendto(msg, addr)
    return msg


def send_data(sock, block, data, addr):
    """DATA: | opcode(2) | block#(2) | data(0~512) |"""
    msg = pack('>HH', OPCODE['DATA'], block) + data
    sock.sendto(msg, addr)
    return msg


def send_error(sock, code, text, addr):
    """ERROR: | opcode(2) | errorcode(2) | errmsg | 0 |"""
    msg = pack('>HH', OPCODE['ERROR'], code) + text.encode('utf-8') + b'\x00'
    sock.sendto(msg, addr)


def print_error(message):
    """서버가 보낸 ERROR 패킷 출력 (File not found, File already exists 등)"""
    code = int.from_bytes(message[2:4], 'big')
    text = message[4:].split(b'\x00')[0].decode('utf-8', errors='replace')
    print(f'Error {code}: {ERROR_CODE.get(code, "Unknown error")}'
          + (f' ({text})' if text else ''))


##################################################
# 수신 함수 (타임아웃 시 마지막 패킷 재전송)
##################################################
def receive_message(sock, last_packet, addr, expected_tid):
    """
    서버 응답을 기다린다.
    - 타임아웃: 마지막으로 보낸 패킷을 재전송, MAX_TRY 초과 시 None 반환
    - 서버 TID(포트)가 다른 곳에서 온 패킷: 무시하고 ERROR(5) 응답
    반환: (message, server_address) 또는 (None, None)
    """
    tries = 0
    while True:
        try:
            message, src = sock.recvfrom(4 + BLOCK_SIZE)
        except socket.timeout:
            tries += 1
            if tries > MAX_TRY:
                return None, None
            print(f'Timeout: 재전송 ({tries}/{MAX_TRY})')
            sock.sendto(last_packet, addr)
            continue

        if expected_tid is not None and src != expected_tid:
            send_error(sock, 5, 'Unknown transfer ID.', src)
            continue
        if len(message) < 4:
            continue
        return message, src


##################################################
# 파일 다운로드
##################################################
def do_download(server_addr, filename):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(TIMEOUT)

    # 다운로드 세션 start
    last_packet = send_request(sock, OPCODE['RRQ'], filename,
                               DEFAULT_TRANSFER_MODE, server_addr)
    print(f'=> RRQ: {filename}')

    file = None            # 첫 DATA를 받은 뒤에 파일을 연다 (오류 시 빈 파일 방지)
    expected_block = 1
    server_tid = None      # 서버가 새로 할당한 포트(TID)가 확정되면 저장
    total = 0
    ok = False

    while True:
        message, src = receive_message(sock, last_packet,
                                       server_tid or server_addr, server_tid)
        if message is None:
            print(f'Error: 서버 응답 없음 ({MAX_TRY}회 재시도 실패)')
            break

        if server_tid is None:
            server_tid = src          # 이후 ACK는 이 주소로 전송

        opcode = int.from_bytes(message[:2], 'big')

        if opcode == OPCODE['DATA']:
            block = int.from_bytes(message[2:4], 'big')
            data = message[4:]

            if block == expected_block:
                if file is None:
                    file = open(filename, 'wb')
                file.write(data)
                total += len(data)
                last_packet = send_ack(sock, block, server_tid)
                print(f'<= DATA #{block} ({len(data)} bytes)  => ACK #{block}')
                expected_block = (block + 1) & 0xFFFF
                if len(data) < BLOCK_SIZE:      # 마지막 블록
                    ok = True
                    break
            elif block < expected_block:
                # 중복 DATA: ACK 가 유실된 경우이므로 ACK만 다시 보낸다
                last_packet = send_ack(sock, block, server_tid)

        elif opcode == OPCODE['ERROR']:
            print_error(message)
            break

        else:
            print(f'Error: unexpected message type: {opcode}')
            break

    if file is not None:
        file.close()
        if not ok:
            os.remove(filename)           # 실패한 전송의 불완전한 파일 삭제
    sock.close()
    if ok:
        print(f'Download complete: {filename} ({total} bytes)')
    return ok


##################################################
# 파일 업로드
##################################################
def do_upload(server_addr, filename):
    if not os.path.isfile(filename):
        print(f'Error: 로컬 파일을 찾을 수 없습니다: {filename}')
        return False

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(TIMEOUT)

    # WRQ 전송 후 ACK(block 0) 수신 -> 서버 TID 확정
    last_packet = send_request(sock, OPCODE['WRQ'], filename,
                               DEFAULT_TRANSFER_MODE, server_addr)
    print(f'=> WRQ: {filename}')

    server_tid = None
    while True:
        message, src = receive_message(sock, last_packet,
                                       server_tid or server_addr, server_tid)
        if message is None:
            print(f'Error: 서버 응답 없음 ({MAX_TRY}회 재시도 실패)')
            sock.close()
            return False
        if server_tid is None:
            server_tid = src

        opcode = int.from_bytes(message[:2], 'big')
        if opcode == OPCODE['ACK'] and int.from_bytes(message[2:4], 'big') == 0:
            break
        if opcode == OPCODE['ERROR']:
            print_error(message)         # 예: File already exists
            sock.close()
            return False
        print(f'Error: unexpected message type: {opcode}')
        sock.close()
        return False

    # 데이터 전송
    block = 1
    total = 0
    ok = False
    with open(filename, 'rb') as file:
        while True:
            data = file.read(BLOCK_SIZE)
            last_packet = send_data(sock, block, data, server_tid)
            total += len(data)
            print(f'=> DATA #{block} ({len(data)} bytes)')

            # 해당 블록의 ACK 를 기다린다 (오래된/중복 ACK는 무시)
            failed = False
            while True:
                message, src = receive_message(sock, last_packet,
                                               server_tid, server_tid)
                if message is None:
                    print(f'Error: 서버 응답 없음 ({MAX_TRY}회 재시도 실패)')
                    failed = True
                    break
                opcode = int.from_bytes(message[:2], 'big')
                if opcode == OPCODE['ACK']:
                    if int.from_bytes(message[2:4], 'big') == block:
                        print(f'<= ACK #{block}')
                        break
                    continue
                if opcode == OPCODE['ERROR']:
                    print_error(message)
                else:
                    print(f'Error: unexpected message type: {opcode}')
                failed = True
                break

            if failed:
                break
            if len(data) < BLOCK_SIZE:       # 마지막 블록 (0바이트 포함)
                ok = True
                break
            block = (block + 1) & 0xFFFF

    sock.close()
    if ok:
        print(f'Upload complete: {filename} ({total} bytes)')
    return ok


##################################################
# 메인
##################################################
if __name__ == "__main__":
    # 사용법: mytftp host [-p port] [get|put] filename
    parser = argparse.ArgumentParser(description='TFTP client program')
    parser.add_argument(dest="host", help="Server IP address or domain name", type=str)
    parser.add_argument("-p", "--port", dest="port", type=int,
                        default=DEFAULT_PORT, help="Server port (default: 69)")
    parser.add_argument(dest="operation", choices=['get', 'put'],
                        help="get or put a file")
    parser.add_argument(dest="filename", help="name of file to transfer", type=str)
    args = parser.parse_args()

    # 도메인네임 또는 IP 주소 -> IP 주소
    try:
        server_ip = socket.gethostbyname(args.host)
    except socket.gaierror:
        print(f'Error: 호스트를 찾을 수 없습니다: {args.host}')
        sys.exit(1)
    server_address = (server_ip, args.port)

    if args.operation == 'get':
        result = do_download(server_address, args.filename)
    else:
        result = do_upload(server_address, args.filename)

    sys.exit(0 if result else 1)
