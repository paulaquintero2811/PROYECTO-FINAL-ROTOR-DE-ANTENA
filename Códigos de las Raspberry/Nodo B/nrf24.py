# ============================================================
# nrf24.py - Driver minimo del nRF24L01(+) para MicroPython
# Copiar este archivo a la raiz de LAS DOS Picos (A y B).
#
# - Paquetes de 32 bytes fijos (se rellenan con ceros).
# - Auto-ACK por hardware (Enhanced ShockBurst) con reintentos:
#   enviar() devuelve True solo si el otro modulo confirmo el paquete.
# - Expone 'reintentos' (ARC del ultimo envio) y 'rpd' (1 si el ultimo
#   paquete recibido llego con mas de -64 dBm), que el nRF24L01 no tiene RSSI.
# ============================================================

from machine import Pin
import time

_CONFIG = 0x00
_EN_AA = 0x01
_EN_RXADDR = 0x02
_SETUP_AW = 0x03
_SETUP_RETR = 0x04
_RF_CH = 0x05
_RF_SETUP = 0x06
_STATUS = 0x07
_OBSERVE_TX = 0x08
_RPD = 0x09
_RX_ADDR_P0 = 0x0A
_RX_ADDR_P1 = 0x0B
_TX_ADDR = 0x10
_RX_PW_P0 = 0x11
_RX_PW_P1 = 0x12
_FIFO_STATUS = 0x17
_DYNPD = 0x1C
_FEATURE = 0x1D

_R_RX_PAYLOAD = 0x61
_W_TX_PAYLOAD = 0xA0
_FLUSH_TX = 0xE1
_FLUSH_RX = 0xE2
_NOP = 0xFF

_RX_DR = 0x40
_TX_DS = 0x20
_MAX_RT = 0x10

_EN_CRC = 0x08
_CRCO = 0x04          # CRC de 2 bytes
_PWR_UP = 0x02
_PRIM_RX = 0x01

PAYLOAD = 32

POTENCIA_DBM = {-18: 0x00, -12: 0x02, -6: 0x04, 0: 0x06}
VELOCIDAD_KBPS = {250: 0x20, 1000: 0x00, 2000: 0x08}


class NRF24:

    def __init__(self, spi, csn, ce, canal=76, velocidad=250, potencia=0,
                 ard_us=1500, arc=15):
        self.spi = spi
        self.csn = csn
        self.ce = ce
        csn.init(Pin.OUT, value=1)
        ce.init(Pin.OUT, value=0)
        self.reintentos = 0
        self.rpd = None
        self._encendido = False
        time.sleep_ms(100)                      # arranque del modulo

        self._w(_CONFIG, _EN_CRC | _CRCO)       # apagado mientras se configura
        self._w(_SETUP_AW, 0x03)                # direcciones de 5 bytes
        if self._r(_SETUP_AW) != 0x03:
            raise OSError('El nRF24L01 no responde: revise SPI (SCK, MOSI, MISO, CSN), '
                          'CE, la alimentacion de 3,3 V y el condensador')

        self._w(_DYNPD, 0)
        self._w(_FEATURE, 0)
        self._w(_SETUP_RETR, ((ard_us // 250 - 1) << 4) | arc)
        self._w(_RF_CH, canal)
        rf = VELOCIDAD_KBPS[velocidad] | POTENCIA_DBM[potencia]
        self._w(_RF_SETUP, rf)
        if self._r(_RF_SETUP) & 0x28 != rf & 0x28:
            raise OSError('El modulo no acepta {} kbps (puede ser un nRF24L01 '
                          'sin "+"; pruebe velocidad=1000)'.format(velocidad))
        self._w(_EN_AA, 0x03)                   # auto-ACK en tuberias 0 y 1
        self._w(_EN_RXADDR, 0x03)
        self._w(_RX_PW_P0, PAYLOAD)
        self._w(_RX_PW_P1, PAYLOAD)
        self._cmd(_FLUSH_TX)
        self._cmd(_FLUSH_RX)
        self._w(_STATUS, _RX_DR | _TX_DS | _MAX_RT)

    # ---------------- acceso SPI ----------------
    def _r(self, reg):
        salida = bytearray((reg & 0x1F, _NOP))
        entrada = bytearray(2)
        self.csn(0)
        self.spi.write_readinto(salida, entrada)
        self.csn(1)
        return entrada[1]

    def _w(self, reg, valor):
        self.csn(0)
        self.spi.write(bytes((0x20 | (reg & 0x1F), valor)))
        self.csn(1)

    def _w_bytes(self, reg, datos):
        self.csn(0)
        self.spi.write(bytes((0x20 | (reg & 0x1F),)))
        self.spi.write(datos)
        self.csn(1)

    def _cmd(self, comando):
        salida = bytearray((comando,))
        entrada = bytearray(1)
        self.csn(0)
        self.spi.write_readinto(salida, entrada)
        self.csn(1)
        return entrada[0]                       # registro STATUS

    # ---------------- uso ----------------
    def direcciones(self, propia, remota):
        """propia: donde este modulo escucha. remota: a quien le envia.
        La tuberia 0 lleva la direccion remota para recibir el auto-ACK."""
        self._w_bytes(_RX_ADDR_P1, propia)
        self._w_bytes(_RX_ADDR_P0, remota)
        self._w_bytes(_TX_ADDR, remota)

    def escuchar(self):
        self._w(_CONFIG, _EN_CRC | _CRCO | _PWR_UP | _PRIM_RX)
        self.ce(1)
        if not self._encendido:
            time.sleep_ms(2)                    # salida de power-down
            self._encendido = True
        else:
            time.sleep_us(150)

    def recibir(self):
        """Devuelve los bytes recibidos (sin el relleno) o None."""
        if self._r(_FIFO_STATUS) & 0x01:        # RX_EMPTY
            return None
        self.rpd = self._r(_RPD) & 0x01
        self.csn(0)
        self.spi.write(bytes((_R_RX_PAYLOAD,)))
        datos = self.spi.read(PAYLOAD)
        self.csn(1)
        self._w(_STATUS, _RX_DR)
        return bytes(datos).rstrip(b'\x00')

    def enviar(self, datos, timeout_ms=150):
        """Envia un paquete. True = el otro modulo lo confirmo (auto-ACK)."""
        if len(datos) > PAYLOAD:
            raise ValueError('Paquete de mas de 32 bytes')
        self.ce(0)
        self._w(_CONFIG, _EN_CRC | _CRCO | _PWR_UP)     # modo TX
        self._w(_STATUS, _TX_DS | _MAX_RT)
        self._cmd(_FLUSH_TX)
        paquete = bytearray(PAYLOAD)
        paquete[:len(datos)] = datos
        self.csn(0)
        self.spi.write(bytes((_W_TX_PAYLOAD,)))
        self.spi.write(paquete)
        self.csn(1)
        self.ce(1)
        time.sleep_us(15)
        self.ce(0)

        ok = False
        inicio = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), inicio) < timeout_ms:
            estado = self._cmd(_NOP)
            if estado & _TX_DS:
                ok = True
                break
            if estado & _MAX_RT:
                break
        self.reintentos = self._r(_OBSERVE_TX) & 0x0F
        if not ok:
            self._cmd(_FLUSH_TX)
        self._w(_STATUS, _TX_DS | _MAX_RT)
        self.escuchar()                         # vuelve a modo recepcion
        return ok

    def apagar(self):
        self.ce(0)
        self._w(_CONFIG, _EN_CRC | _CRCO)
        self._encendido = False
