"""
시리얼 포트 관리 모듈 - bb-websim용
"""

import serial
import serial.tools.list_ports
import logging
import os
import re
from typing import List, Dict, Optional, NamedTuple

# 로깅 설정
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PortInfo(NamedTuple):
    """시리얼 포트 정보"""
    device: str
    name: str
    description: str
    hwid: str
    vid: Optional[int]
    pid: Optional[int]
    serial_number: Optional[str]
    location: Optional[str]
    manufacturer: Optional[str]
    product: Optional[str]
    interface: Optional[str]
    port_type: str  # 'system', 'usb', 'bluetooth', 'unknown'


class SerialPortManager:
    """시리얼 포트를 관리하는 클래스"""
    
    def __init__(self):
        """포트 관리자 초기화"""
        self.available_ports = []
        self.port_details = {}
        logger.info("SerialPortManager 초기화")
    
    def scan_ports(self) -> List[Dict]:
        """
        사용 가능한 시리얼 포트 자동 스캔
        
        Returns:
            List[Dict]: 포트 정보가 포함된 딕셔너리 목록
        """
        available_ports = []
        self.port_details = {}
        
        # pyserial의 list_ports를 사용하여 시스템의 모든 시리얼 포트 스캔
        ports = serial.tools.list_ports.comports()
        
        for port in ports:
            port_info = self._analyze_port(port)
            port_dict = {
                'device': port_info.device,
                'name': port_info.name,
                'description': port_info.description,
                'type': port_info.port_type,
                'hwid': port_info.hwid,
                'vid': port_info.vid,
                'pid': port_info.pid,
                'serial_number': port_info.serial_number,
                'manufacturer': port_info.manufacturer,
                'product': port_info.product,
                'location': port_info.location,
                'interface': port_info.interface,
                'available': self._test_port_access(port_info.device)
            }
            
            available_ports.append(port_dict)
            self.port_details[port_info.device] = port_info
            
            logger.debug(f"포트 발견: {port_info.device} ({port_info.port_type}) - {port_info.description}")
        
        # 포트 타입별로 정렬 (시스템 포트 먼저, 그 다음 USB)
        available_ports.sort(key=lambda x: (
            0 if x['type'] == 'system' else 1 if x['type'] == 'usb' else 2,
            x['device']
        ))
        
        self.available_ports = available_ports
        logger.info(f"포트 스캔 완료: {len(available_ports)}개 포트 발견")
        return available_ports
    
    def _analyze_port(self, port) -> PortInfo:
        """
        포트 정보를 분석하여 타입을 결정
        
        Args:
            port: ListPortInfo 객체
            
        Returns:
            PortInfo: 분석된 포트 정보
        """
        device = port.device
        description = port.description or "Unknown"
        hwid = port.hwid or ""
        
        # 포트 타입 결정
        port_type = "unknown"
        
        # Linux/Unix 시스템에서 포트 타입 분류
        if device.startswith('/dev/'):
            if re.match(r'/dev/ttyS\d+', device):
                port_type = "system"  # 내장 시리얼 포트
            elif re.match(r'/dev/ttyUSB\d+', device):
                port_type = "usb"     # USB-to-Serial 어댑터
            elif re.match(r'/dev/ttyACM\d+', device):
                port_type = "usb"     # USB CDC ACM 디바이스
            elif re.match(r'/dev/rfcomm\d+', device):
                port_type = "bluetooth"
        # Windows 시스템
        elif device.startswith('COM'):
            if "USB" in hwid.upper() or "VID_" in hwid.upper():
                port_type = "usb"
            else:
                port_type = "system"
        
        # VID/PID 추출
        vid = None
        pid = None
        if hwid:
            vid_match = re.search(r'VID_([0-9A-F]{4})', hwid.upper())
            pid_match = re.search(r'PID_([0-9A-F]{4})', hwid.upper())
            if vid_match:
                vid = int(vid_match.group(1), 16)
            if pid_match:
                pid = int(pid_match.group(1), 16)
        
        return PortInfo(
            device=device,
            name=port.name or device,
            description=description,
            hwid=hwid,
            vid=vid,
            pid=pid,
            serial_number=port.serial_number,
            location=port.location,
            manufacturer=port.manufacturer,
            product=port.product,
            interface=port.interface,
            port_type=port_type
        )
    
    def _test_port_access(self, port_device: str) -> bool:
        """
        포트 접근 가능성 테스트
        
        Args:
            port_device: 포트 디바이스 경로
            
        Returns:
            bool: 접근 가능 여부
        """
        try:
            # 짧은 타임아웃으로 연결 테스트
            test_connection = serial.Serial()
            test_connection.port = port_device
            test_connection.timeout = 0.1
            test_connection.open()
            test_connection.close()
            return True
        except (serial.SerialException, OSError, PermissionError) as e:
            logger.debug(f"포트 {port_device} 접근 테스트 실패: {e}")
            return False
    
    def get_ports_by_type(self, port_type: str = None) -> List[Dict]:
        """
        타입별 포트 목록 반환
        
        Args:
            port_type: 포트 타입 ('system', 'usb', 'bluetooth', None=전체)
            
        Returns:
            List[Dict]: 필터링된 포트 목록
        """
        if port_type is None:
            return self.available_ports
        
        return [port for port in self.available_ports if port['type'] == port_type]
    
    def get_system_serial_ports(self) -> List[Dict]:
        """시스템 내장 시리얼 포트 목록 반환"""
        return self.get_ports_by_type('system')
    
    def get_usb_serial_ports(self) -> List[Dict]:
        """USB 시리얼 포트 목록 반환"""
        return self.get_ports_by_type('usb')
    
    def auto_detect_best_port(self) -> Optional[str]:
        """
        가장 적합한 포트 자동 선택
        우선순위: 사용 가능한 USB 시리얼 > 시스템 시리얼
        
        Returns:
            Optional[str]: 선택된 포트 또는 None
        """
        self.scan_ports()
        
        # 사용 가능한 포트들만 필터링
        available_ports = [p for p in self.available_ports if p['available']]
        
        if not available_ports:
            logger.warning("사용 가능한 포트가 없습니다.")
            return None
        
        # USB 시리얼 포트 우선
        usb_ports = [p for p in available_ports if p['type'] == 'usb']
        if usb_ports:
            selected = usb_ports[0]['device']
            logger.info(f"USB 시리얼 포트 자동 선택: {selected}")
            return selected
        
        # 시스템 시리얼 포트
        system_ports = [p for p in available_ports if p['type'] == 'system']
        if system_ports:
            selected = system_ports[0]['device']
            logger.info(f"시스템 시리얼 포트 자동 선택: {selected}")
            return selected
        
        # 기타 포트
        if available_ports:
            selected = available_ports[0]['device']
            logger.info(f"기타 포트 자동 선택: {selected}")
            return selected
        
        return None
    
    def get_port_display_info(self) -> List[Dict]:
        """
        웹 인터페이스용 포트 표시 정보 반환
        
        Returns:
            List[Dict]: 웹에서 표시할 포트 정보
        """
        result = []
        for port in self.available_ports:
            display_name = port['device']
            
            # 포트 타입 아이콘 추가
            type_icon = {
                'system': '🔌',
                'usb': '🔗', 
                'bluetooth': '📱',
                'unknown': '❓'
            }.get(port['type'], '❓')
            
            # 상태 표시
            status_icon = '✅' if port['available'] else '❌'
            
            # 추가 정보
            extra_info = []
            if port['manufacturer']:
                extra_info.append(port['manufacturer'])
            if port['product']:
                extra_info.append(port['product'])
            elif port['description'] and port['description'] != 'Unknown':
                extra_info.append(port['description'])
            
            extra_text = f" ({', '.join(extra_info)})" if extra_info else ""
            
            display_name = f"{type_icon} {display_name}{extra_text} {status_icon}"
            
            result.append({
                'value': port['device'],
                'display': display_name,
                'available': port['available'],
                'type': port['type'],
                'recommended': port['type'] == 'usb' and port['available']
            })
        
        return result