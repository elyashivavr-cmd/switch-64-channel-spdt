import serial
import serial.tools.list_ports
import time
import logging
import random
import sys

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', datefmt='%Y-%m-%d %H:%M:%S',stream = sys.stdout)
logger = logging.getLogger(__name__)


class Numato64Relay:
    CHANNEL_MAP = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz[\\"
    # שנה ל-False כשאתה מחבר את המכשיר הפיזי למחשב.
    def __init__(self, port, baudrate=115200, timeout=1, offline=True):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.serial_conn = None
        self.offline = offline
        self._mock_connected = False
        self._mock_state = {}  # ישמור את מצב המתגים הוירטואלי

    def _get_char_channel(self, relay_num):
        if 0 <= relay_num <= 63:
            return self.CHANNEL_MAP[relay_num]
        raise ValueError(f"Relay number {relay_num} out of bounds (0-63)")

    # ---------------------------------------------------------
    # התערבות בשכבת התקשורת לטובת ה-Offline
    # ---------------------------------------------------------
    def _verify_connection(self):
        if self.offline:
            if self._mock_connected:
                return True
            logger.error(f"[COM ERROR] OFFLINE MODE: Not connected. Did you call connect()?")
            return False
        if self.serial_conn and self.serial_conn.is_open:
            return True
        available_ports = [com.device for com in serial.tools.list_ports.comports()]
        if self.port not in available_ports:
            logger.error(f"[COM ERROR] Port {self.port} is invalid. Available: {available_ports}")
        else:
            logger.error(f"[COM ERROR] Port {self.port} is available but not connected.")
        return False


    def _send_cmd(self, cmd):
        # -- לוגיקת Offline (Mock) --
        if self.offline:
            time.sleep(0.01)  # דימוי קל של השהיית חומרה
            if cmd == "relay readall":
                # בניית המחרוזת הבינארית מהזיכרון הוירטואלי שלנו והמרה להקסדצימל (כמו בחומרה)
                bin_str = "".join([self._mock_state[i] for i in range(63, -1, -1)])
                hex_str = hex(int(bin_str, 2))[2:].zfill(16).upper()
                return f"{cmd}\n{hex_str}"  # מדמה את התשובה של המכשיר
            elif cmd.startswith("relay on "):
                char = cmd.split(" ")[-1]
                idx = self.CHANNEL_MAP.index(char)
                self._mock_state[idx] = '1'
                return cmd
            elif cmd.startswith("relay off "):
                char = cmd.split(" ")[-1]
                idx = self.CHANNEL_MAP.index(char)
                self._mock_state[idx] = '0'
                return cmd
            elif cmd.startswith("relay writeall "):
                hex_val = cmd.split(" ")[-1]
                bin_str = bin(int(hex_val, 16))[2:].zfill(64)
                for i, bit in enumerate(bin_str[::-1]):
                    self._mock_state[i] = bit
                return cmd
            return cmd

        # -- לוגיקת חומרה אמיתית --
        try:
            self.serial_conn.write((cmd + '\r').encode('utf-8'))
            time.sleep(0.05)
            return self.serial_conn.read_until(b'>').decode('utf-8', errors='ignore').strip()
        except Exception as e:
            logger.error(f"[WRITE ERROR] Failed to send command '{cmd}': {e}")
            return None

    # ---------------------------------------------------------
    # ניהול תקשורת
    # ---------------------------------------------------------
    def connect(self):
        if self.offline:
            logger.info(" [OFFLINE MODE] Simulating connection...")
            self._mock_connected = True
            # הגרלה רנדומלית של מצב התחלתי לכל ה-64 מתגים (0 או 1)
            self._mock_state = {i: str(random.randint(0, 1)) for i in range(64)}
            logger.info(" [OFFLINE MODE] Connected and initialized with random states.")
            return True
        logger.info(f"Attempting to connect to {self.port}...")
        available_ports = [port.device for port in serial.tools.list_ports.comports()]
        if self.port not in available_ports:
            logger.error(f"Port {self.port} not found. Available: {available_ports}")
            return False
        try:
            self.serial_conn = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
            logger.info(f"Connected successfully to {self.port}.")
            return True
        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            return False

    def disconnect(self):
        if self.offline:
            self._mock_connected = False
            logger.info(" [OFFLINE MODE] Disconnected.")
            return

        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
            logger.info(f"Connection to {self.port} closed.")

    # ---------------------------------------------------------
    # פונקציות עזר ופקודות (נשארו זהות לחלוטין!)
    # ---------------------------------------------------------

    # להוסיף שורת ולידציה לביצוע קנפוג מצבים נכון
    def _set_state(self, relays, state):
        if not self._verify_connection():
            return False
        relays = [relays] if isinstance(relays, int) else relays
        logger.info(f"Turning {state.upper()} relays: {relays}...")
        success = True
        for relay in relays:
            if self._send_cmd(f"relay {state} {self._get_char_channel(relay)}") is None:
                success = False
        if success:
            logger.info(f"Relays {relays} turned {state}.")
        return success

    def _write_all(self, hex_val, action):
        if not self._verify_connection():
            return False
        logger.info(f"Turning {action} ALL relays...")
        if self._send_cmd(f"Relay writeall {hex_val}") is not None:
            logger.info(f"All relays turned {action}.")
            return True
        return False

    def close_relay(self, relays):
         self._set_state(relays, "on")
         # self.get_relays_status(relays)

    def open_relay(self, relays):
         self._set_state(relays, "off")

    def close_all_relays(self):
         self._write_all("ffffffffffffffff", "All relays close")

    def open_all_relay(self):
         self._write_all("0000000000000000", "All relays open")

    def get_status_all(self):
        if not self._verify_connection():
            return None
        res = self._send_cmd("relay readall")
        if res is None:
            return None
        hex_str = next((line.strip() for line in res.split('\n') if len(line.strip()) == 16), "0" * 16)
        binary_str = bin(int(hex_str, 16))[2:].zfill(64)[::-1]
        return {i: bit for i, bit in enumerate(binary_str)}


    def get_relays_status(self, relays):
        if not self._verify_connection():
            return None
        relays = [relays] if isinstance(relays, int) else relays
        all_status = self.get_status_all()
        if all_status is None:
            return None
        status_dict = {f"Relay {relay}": all_status[relay] for relay in relays if 0 <= relay <= 63}
        # הדפסה בדיוק בפורמט המבוקש שורה אחרי שורה
        for relay_name, state in status_dict.items():
            logger.info(f"'{relay_name}' : '{state}'")
        return status_dict


if __name__ == "__main__":
    relay_board = Numato64Relay(port="COM3")
    relay_board.connect()
    relay_board.close_relay([10,5])
    new_status = relay_board.get_relays_status([5, 10])


    # if relay_board.connect():
    #     try:
    #         logger.info("--- Checking Random State ---")
    #         initial_status = relay_board.get_relays_status([5, 10])
    #
    #         logger.info("--- Relays close ---")
    #         relay_board.close_relay([5, 10])
    #         new_status = relay_board.get_relays_status([5, 10])
    #
    #     finally:
    #         relay_board.disconnect()
