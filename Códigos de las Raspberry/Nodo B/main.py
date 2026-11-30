# ============================================================
# NODO B - nRF24L01 + CONTROL REMOTO IR  (el que va en el techo)
# RCA VH226E / VH326F - Raspberry Pi Pico 2W - MicroPython
# Copiar a la raiz del Pico B: main.py y nrf24.py
#
# Este nodo NO usa WiFi: recibe las ordenes del Pico A solo por nRF24L01.
#
# Que hace:
#   1. Envia un latido por radio cada segundo para que A sepa que esta en linea.
#   2. Recibe las ordenes, las confirma y las emite por el LED IR en NEC.
#   3. Giro sostenido: mientras A envie "sigue presionado" (S|seq), B emite una
#      repeticion NEC cada 108 ms. Si la senal deja de llegar 1 s, se detiene solo.
#
# MONTAJE IR SIN TRANSISTOR:
#   GP15 (pin fisico 20) -> resistencia de 150 ohm -> anodo LED IR
#   catodo LED IR (pata corta / lado plano) -> GND (pin fisico 18)
#
# CONEXION nRF24L01 -> Pico B (igual que en el Pico A)
#   VCC  -> 3V3(OUT)  pin 36   (NUNCA a 5 V)
#   GND  -> GND       pin 38
#   SCK  -> GP18      pin 24
#   MOSI -> GP19      pin 25
#   MISO -> GP16      pin 21
#   CSN  -> GP20      pin 26
#   CE   -> GP17      pin 22
#
# LED de la placa: encendido = enlace con A activo; parpadea = sin enlace;
#                  parpadeo rapido continuo = nRF24L01 mal conectado.
# ============================================================

from machine import Pin, PWM, SPI, mem32, disable_irq, enable_irq
import time
import os
from nrf24 import NRF24

# ============================================================
# 1. CONFIGURACION
# ============================================================

# nRF24L01: debe coincidir con el Pico A (direcciones cruzadas)
CANAL_NRF = 76
VELOCIDAD_NRF = 250
POTENCIA_NRF = 0
DIR_A = b'RCA-A'              # a quien le envia B
DIR_B = b'RCA-B'              # donde escucha B
PIN_SCK, PIN_MOSI, PIN_MISO, PIN_CSN, PIN_CE = 18, 19, 16, 20, 17

LATIDO_MS = 1000              # periodo del latido hacia A
VIGENCIA_MS = 3000            # sin entregar nada a A durante esto = enlace caido
VENTANA_DUPLICADO_MS = 3000   # misma seq dentro de esta ventana = reintento de A
MAX_SEGUNDOS = 30
# Las ordenes de "un pulso" (presets, INITIAL, MEMORY) se emiten como trama +
# repeticiones durante este tiempo, igual que al pulsar una tecla del control real.
# Una sola trama aislada a veces no la toma la consola. 0 = solo la trama.
MIN_EMISION_S = 0.25
VIGILANCIA_SOSTENIDO_MS = 1000  # sin "S|seq" durante esto = se detiene el giro sostenido
MAX_SOSTENIDO_MS = 60000        # duracion maxima de un giro sostenido
COMANDOS_SOSTENIDO = ('CW', 'CCW')

PIN_IR = 15                   # GP15 = pin fisico 20 de la placa
FRECUENCIA_IR = 38000
DUTY_ON = 21845               # ~33 %
LSB_PRIMERO = True            # NEC estandar


# ============================================================
# 2. HARDWARE IR
# ============================================================

def fijar_corriente_12mA(num_gpio):
    """El GPIO del RP2350 sale por defecto con 4 mA de 'drive'; se sube a 12 mA."""
    maquina = os.uname().machine
    if "RP2350" in maquina:
        base = 0x40038000           # PADS_BANK0 en RP2350
    elif "RP2040" in maquina:
        base = 0x4001C000           # PADS_BANK0 en RP2040
    else:
        print("Aviso: chip no reconocido, drive sin cambiar")
        return
    reg = base + 4 + 4 * num_gpio
    mem32[reg] = (mem32[reg] & ~0x30) | (3 << 4)    # bits 5:4 = 3 -> 12 mA
    print("Drive GPIO", num_gpio, "=", (2, 4, 8, 12)[(mem32[reg] >> 4) & 3], "mA")


pin_ir = Pin(PIN_IR, Pin.OUT, value=0)
fijar_corriente_12mA(PIN_IR)
ir_pwm = PWM(pin_ir)
ir_pwm.freq(FRECUENCIA_IR)
ir_pwm.duty_u16(0)

# Codigos capturados con FNIRSI LCR-P1
DIRECCION = 0x06F9
COMANDOS = {
    "INITIAL": 0x10EF,
    "CW": 0x11EE,
    "CCW": 0x12ED,
    "MEMORY": 0x13EC,
    "PRESET_A": 0x04FB,
    "PRESET_B": 0x05FA,
    "PRESET_C": 0x06F9,
    "PRESET_D": 0x07F8,
    "PRESET_E": 0x08F7,
    "PRESET_F": 0x09F6,
    "PRESET_G": 0x0AF5,
    "PRESET_H": 0x0BF4,
    "PRESET_I": 0x0CF3,
    "PRESET_J": 0x0DF2,
    "PRESET_U": 0x0EF1,
    "PRESET_L": 0x0FF0,
}

# Tiempos NEC en microsegundos
T_CAB_MARCA = 9000
T_CAB_ESPACIO = 4500
T_REP_ESPACIO = 2250
T_BIT_MARCA = 560
T_CERO = 560
T_UNO = 1690
T_PERIODO_MS = 108


class TransmisorIR:

    def __init__(self, pwm, duty):
        self.pwm = pwm
        self.duty = duty

    def _emitir(self, tiempos):
        """Espera contra un reloj absoluto para que el retardo no se acumule.
        Las interrupciones (USB, temporizadores) se apagan durante la trama
        (68 ms) o la repeticion (12 ms) para que ningun pulso se alargue.
        La portadora de 38 kHz la genera el PWM por hardware."""
        pwm = self.pwm
        duty = self.duty
        encendido = True
        estado_irq = disable_irq()
        try:
            t = time.ticks_us()
            for d in tiempos:
                pwm.duty_u16(duty if encendido else 0)
                t = time.ticks_add(t, d)
                while time.ticks_diff(t, time.ticks_us()) > 0:
                    pass
                encendido = not encendido
        finally:
            pwm.duty_u16(0)
            enable_irq(estado_irq)

    def _trama(self, direccion, comando):
        bytes_ = [(direccion >> 8) & 0xFF, direccion & 0xFF,
                  (comando >> 8) & 0xFF, comando & 0xFF]
        tiempos = [T_CAB_MARCA, T_CAB_ESPACIO]
        for b in bytes_:
            orden = range(8) if LSB_PRIMERO else range(7, -1, -1)
            for bit in orden:
                tiempos.append(T_BIT_MARCA)
                tiempos.append(T_UNO if b & (1 << bit) else T_CERO)
        tiempos.append(T_BIT_MARCA)
        return tiempos

    def enviar(self, direccion, comando, segundos=0):
        """Una trama y, si segundos > 0, codigos de repeticion cada 108 ms."""
        inicio = time.ticks_ms()
        self._emitir(self._trama(direccion, comando))
        repeticion = [T_CAB_MARCA, T_REP_ESPACIO, T_BIT_MARCA]
        n = 1
        while time.ticks_diff(time.ticks_ms(), inicio) < segundos * 1000:
            objetivo = time.ticks_add(inicio, n * T_PERIODO_MS)
            while time.ticks_diff(objetivo, time.ticks_ms()) > 0:
                pass
            self._emitir(repeticion)
            n += 1
        time.sleep_ms(T_PERIODO_MS)
        return n - 1

    # Para el giro sostenido: la trama y las repeticiones se emiten por separado
    # para que el programa siga atendiendo el radio entre una y otra.
    def emitir_trama(self, direccion, comando):
        self._emitir(self._trama(direccion, comando))

    def emitir_repeticion(self):
        self._emitir([T_CAB_MARCA, T_REP_ESPACIO, T_BIT_MARCA])


transmisor = TransmisorIR(ir_pwm, DUTY_ON)


# ============================================================
# 3. CAPA DE ENLACE A-B POR nRF24L01
# ============================================================

class EnlaceNRF:

    def __init__(self):
        spi = SPI(0, baudrate=2000000, polarity=0, phase=0,
                  sck=Pin(PIN_SCK), mosi=Pin(PIN_MOSI), miso=Pin(PIN_MISO))
        # ARD distinto al de A (1500 us) para que reintentos simultaneos no choquen.
        self.radio = NRF24(spi, Pin(PIN_CSN), Pin(PIN_CE), canal=CANAL_NRF,
                           velocidad=VELOCIDAD_NRF, potencia=POTENCIA_NRF,
                           ard_us=1750)
        self.radio.direcciones(DIR_B, DIR_A)
        self.radio.escuchar()

    def enviar(self, texto):
        return self.radio.enviar(texto.encode())

    def reintentos(self):
        return self.radio.reintentos

    def recibir(self):
        datos = self.radio.recibir()
        if datos is None:
            return None
        try:
            return datos.decode()
        except UnicodeError:
            return None

    def cerrar(self):
        self.radio.apagar()


# ============================================================
# 4. LOGICA DEL NODO B
# ============================================================

class NodoB:

    def __init__(self, enlace):
        self.enlace = enlace
        self.ultimo_seq = 0
        self.t_ultimo_seq = 0
        self.ultima_ack = ''
        self.ultimo_ok = None         # ultima vez que A confirmo un paquete
        self.reint_anterior = 0
        self.contador = 0
        self.sost = None              # giro sostenido en curso
        self.fin_sost = None          # (seq, mensaje F) del ultimo giro sostenido

    def enlace_activo(self):
        return (self.ultimo_ok is not None and
                time.ticks_diff(time.ticks_ms(), self.ultimo_ok) < VIGENCIA_MS)

    def entregar(self, texto, intentos=1):
        """Envia a A; True si el modulo de A confirmo el paquete."""
        for i in range(intentos):
            if self.enlace.enviar(texto):
                self.ultimo_ok = time.ticks_ms()
                return True
            if i < intentos - 1:
                time.sleep_ms(30)
        return False

    def latido(self):
        self.contador = self.contador % 9999 + 1
        ok = self.entregar('H|{}|{}'.format(self.contador, self.reint_anterior))
        self.reint_anterior = self.enlace.reintentos() if ok else 15

    def atender(self):
        while True:
            texto = self.enlace.recibir()
            if texto is None:
                return
            self.ultimo_ok = time.ticks_ms()
            campos = texto.split('|')
            try:
                if campos[0] == 'C' and len(campos) == 4:
                    self.orden(int(campos[1]), campos[2], float(campos[3]))
                elif campos[0] == 'M' and len(campos) == 3:
                    self.sostener(int(campos[1]), campos[2])
                elif campos[0] == 'S' and len(campos) == 2:
                    self.seguir(int(campos[1]))
                elif campos[0] == 'P' and len(campos) == 2:
                    self.soltar(int(campos[1]))
                else:
                    print('Mensaje desconocido:', texto)
            except (ValueError, IndexError):
                print('Mensaje mal formado:', texto)

    def orden(self, seq, comando, segundos):
        ahora = time.ticks_ms()
        if (seq == self.ultimo_seq and
                time.ticks_diff(ahora, self.t_ultimo_seq) < VENTANA_DUPLICADO_MS):
            # Reintento de A porque se perdio la confirmacion: se confirma otra vez
            # pero NO se repite la accion (el rotor giraria dos veces).
            self.entregar(self.ultima_ack, 3)
            print('Duplicado #{} ignorado'.format(seq))
            return
        if self.sost is not None:
            self._terminar_sostenido('nueva orden')
        self.ultimo_seq = seq
        self.t_ultimo_seq = ahora

        if comando not in COMANDOS or not 0 <= segundos <= MAX_SEGUNDOS:
            self.ultima_ack = 'A|{}|ERR'.format(seq)
            self.entregar(self.ultima_ack, 3)
            print('Orden rechazada:', comando, segundos)
            return

        self.ultima_ack = 'A|{}|OK'.format(seq)
        self.entregar(self.ultima_ack, 3)
        print('#{} {} {:.1f} s -> IR dir {} cod {}'.format(
            seq, comando, segundos, hex(DIRECCION), hex(COMANDOS[comando])))
        reps = transmisor.enviar(DIRECCION, COMANDOS[comando], max(segundos, MIN_EMISION_S))
        # La ventana de duplicados se cuenta desde el final: los reintentos que
        # llegaron mientras se emitia el IR quedan en cola y no deben ejecutarse.
        self.t_ultimo_seq = time.ticks_ms()
        self.entregar('F|{}|{}'.format(seq, reps), 5)
        print('   terminado,', reps, 'repeticiones')

    # ---- giro sostenido ----
    def sostener(self, seq, comando):
        ahora = time.ticks_ms()
        es_reintento = (self.sost is not None and self.sost['seq'] == seq) or (
            seq == self.ultimo_seq and
            time.ticks_diff(ahora, self.t_ultimo_seq) < VENTANA_DUPLICADO_MS)
        if es_reintento:
            self.entregar(self.ultima_ack, 3)
            print('Duplicado #{} ignorado'.format(seq))
            return
        if self.sost is not None:
            self._terminar_sostenido('reemplazado')
        self.ultimo_seq = seq
        self.t_ultimo_seq = ahora

        if comando not in COMANDOS_SOSTENIDO:
            self.ultima_ack = 'A|{}|ERR'.format(seq)
            self.entregar(self.ultima_ack, 3)
            print('Giro sostenido rechazado:', comando)
            return

        self.ultima_ack = 'A|{}|OK'.format(seq)
        self.entregar(self.ultima_ack, 3)
        print('#{} {} sostenido -> IR dir {} cod {}'.format(
            seq, comando, hex(DIRECCION), hex(COMANDOS[comando])))
        inicio = time.ticks_ms()
        transmisor.emitir_trama(DIRECCION, COMANDOS[comando])
        self.sost = {
            'seq': seq,
            'cmd': comando,
            'inicio': inicio,
            'proximo': time.ticks_add(inicio, T_PERIODO_MS),   # NEC: repeticion a 108 ms
            'limite': time.ticks_add(time.ticks_ms(), VIGILANCIA_SOSTENIDO_MS),
            'reps': 0,
        }

    def seguir(self, seq):
        if self.sost is not None and self.sost['seq'] == seq:
            self.sost['limite'] = time.ticks_add(time.ticks_ms(), VIGILANCIA_SOSTENIDO_MS)

    def soltar(self, seq):
        if self.sost is not None and self.sost['seq'] == seq:
            self._terminar_sostenido('soltado')
        elif self.fin_sost is not None and self.fin_sost[0] == seq:
            self.entregar(self.fin_sost[1], 3)     # reintento de A: se repite el aviso

    def _terminar_sostenido(self, motivo):
        s = self.sost
        self.sost = None
        self.t_ultimo_seq = time.ticks_ms()
        fin = 'F|{}|{}'.format(s['seq'], s['reps'])
        self.fin_sost = (s['seq'], fin)
        self.entregar(fin, 5)
        print('   {} sostenido detenido ({}), {} repeticiones'.format(
            s['cmd'], motivo, s['reps']))

    def tick(self):
        """Se llama en cada vuelta del bucle: emite la repeticion NEC cuando toca
        y detiene el giro si dejo de llegar la senal de A."""
        s = self.sost
        if s is None:
            return
        ahora = time.ticks_ms()
        if time.ticks_diff(ahora, s['limite']) > 0:
            self._terminar_sostenido('sin senal de A')
            return
        if time.ticks_diff(ahora, s['inicio']) > MAX_SOSTENIDO_MS:
            self._terminar_sostenido('tiempo maximo')
            return
        if time.ticks_diff(ahora, s['proximo']) >= 0:
            transmisor.emitir_repeticion()
            s['reps'] += 1
            s['proximo'] = time.ticks_add(s['proximo'], T_PERIODO_MS)
            if time.ticks_diff(s['proximo'], time.ticks_ms()) < 0:
                s['proximo'] = time.ticks_add(time.ticks_ms(), T_PERIODO_MS)


def main():
    led = Pin('LED', Pin.OUT)
    led.value(0)
    enlace = None
    try:
        print('Nodo B (IR) iniciado - GPIO', PIN_IR, '-', FRECUENCIA_IR, 'Hz')
        try:
            enlace = EnlaceNRF()
        except OSError as error:
            print('ERROR:', error)
            while True:                         # parpadeo rapido = revisar cableado
                led.toggle()
                time.sleep_ms(100)
        print('nRF24L01 listo: canal', CANAL_NRF, '-', VELOCIDAD_NRF, 'kbps')
        nodo = NodoB(enlace)
        ultimo_latido = time.ticks_add(time.ticks_ms(), -LATIDO_MS)
        parpadeo = time.ticks_ms()
        while True:
            # Durante un giro sostenido no se envian latidos: asi el radio de B
            # queda escuchando la senal de A (A lo cuenta como en linea mientras tanto).
            if (nodo.sost is None and
                    time.ticks_diff(time.ticks_ms(), ultimo_latido) >= LATIDO_MS):
                nodo.latido()
                ultimo_latido = time.ticks_ms()
            nodo.atender()
            nodo.tick()
            if nodo.enlace_activo():
                led.value(1)
            elif time.ticks_diff(time.ticks_ms(), parpadeo) >= 250:
                led.toggle()                    # buscando al Pico A
                parpadeo = time.ticks_ms()
            time.sleep_ms(2 if nodo.sost is not None else 5)
    except KeyboardInterrupt:
        print('\nPrograma detenido por el usuario.')
    finally:
        ir_pwm.duty_u16(0)
        ir_pwm.deinit()
        Pin(PIN_IR, Pin.OUT, value=0)
        if enlace is not None:
            enlace.cerrar()
        led.value(0)
        print('LED infrarrojo apagado. Fin del programa.')


if __name__ == '__main__':
    main()
