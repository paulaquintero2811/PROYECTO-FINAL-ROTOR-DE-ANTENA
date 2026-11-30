# PROYECTO-FINAL-ROTOR-DE-ANTENA
# Control inalámbrico de largo alcance para el rotor de antena RCA VH226E

Proyecto final del curso **Comunicaciones Digitales**, Ingeniería en Telecomunicaciones, Universidad Militar Nueva Granada (noviembre de 2026).

**Integrantes:** William Enrique Galvis Correa, Paula Valentina Quintero Rincón y Ediem Andrey Valero Sarmiento.
**Docente:** José Rugeles.

## Descripción

El rotor RCA VH226E se maneja desde una consola que solo recibe órdenes de su control remoto infrarrojo. Este sistema permite moverlo desde el celular a cientos de metros, sin modificar la consola ni el rotor:

```
Celular ──WiFi──► Nodo A (Pico 2W) ══ nRF24L01+ PA+LNA ══► Nodo B (Pico 2W) ──IR NEC──► Consola RCA ──► Rotor
```

- **Nodo A:** crea la red WiFi `ROTOR-RCA` y sirve la página de control en `http://192.168.4.1`. Reenvía cada orden al nodo B por radio y espera su confirmación.
- **Nodo B:** recibe las órdenes por el nRF24L01+ y las emite con un LED infrarrojo usando el protocolo NEC, con los mismos códigos del control original.

## Contenido del repositorio

```
codigos/
  nodo_A/            main.py, index.html, nrf24.py   (página web + radio)
  nodo_B/            main.py, nrf24.py               (radio + LED infrarrojo)
esquematicos_kicad/  Proyectos KiCad 7 de los dos nodos, librería propia y PDF
mediciones_rotor_rca/
  1_analizador_logico/  Capturas .sal de Saleae Logic 2 y capturas de pantalla (Figuras 13 a 16)
  2_espectro/           Medición FileName_#9 del Anritsu MS2724B (CSV e imágenes)
  3_app_wifi/           Capturas de la aplicación WiFi Analyzer
  4_exportados_csv/     Transacciones SPI y transiciones del LED decodificadas
  5_scripts/            Scripts de Python para decodificar y analizar las mediciones
  LEEME.txt             Detalle de cada archivo
informe/             Informe final (Word y PDF)
fotos/               Registro fotográfico del proyecto
videos/              Videos del funcionamiento
```

## Cómo cargar los programas

1. Instalar el firmware de MicroPython para la Raspberry Pi Pico 2W.
2. Abrir Thonny y elegir el intérprete *MicroPython (Raspberry Pi Pico)*.
3. Guardar en la raíz de cada placa los archivos de su carpeta:
   - Nodo A: `main.py`, `index.html` y `nrf24.py`
   - Nodo B: `main.py` y `nrf24.py`
4. Alimentar las dos placas. Conectar el celular a la red `ROTOR-RCA` (contraseña `12345678`) y abrir `http://192.168.4.1`.

El LED de cada placa indica el estado del enlace: encendido fijo = enlace activo; parpadeo = buscando al otro nodo.

## Conexiones

nRF24L01+ (igual en los dos nodos, bus SPI0):

| nRF24L01+ | Pico 2W | Pin físico |
|---|---|---|
| VCC | 3V3(OUT) | 36 |
| GND | GND | 38 |
| SCK | GP18 | 24 |
| MOSI | GP19 | 25 |
| MISO | GP16 | 21 |
| CSN | GP20 | 26 |
| CE | GP17 | 22 |
| IRQ | sin conectar | – |

LED infrarrojo (solo nodo B): GP15 (pin 20) → resistencia de 150 Ω → ánodo del LED; cátodo → GND (pin 18).

## Parámetros principales

| Enlace | Configuración |
|---|---|
| WiFi (celular – nodo A) | Red `ROTOR-RCA`, canal 6, IP 192.168.4.1. Rutas HTTP: `/`, `/estado`, `/cmd`, `/sostener`, `/seguir`, `/soltar` |
| nRF24L01+ (nodo A – nodo B) | Canal 76 (2476 MHz), 250 kbps, auto-ACK con 15 reintentos, ARD 1500 µs, CRC de 2 bytes, carga de 32 bytes, direcciones `RCA-A` y `RCA-B` |
| Infrarrojo (nodo B – consola) | NEC, portadora de 38 kHz con ciclo útil del 33 %, dirección 0x06F9; mínimo 0,25 s de códigos de repetición por orden |

Códigos NEC de la consola: INITIAL 0x10EF, CW 0x11EE, CCW 0x12ED, MEMORY 0x13EC, PRESET_A a PRESET_L 0x04FB a 0x0FF0.

## Videos

| Video | Contenido | Enlace |
|---|---|---|
| 1 | Montaje y funcionamiento en el laboratorio | [https://drive.google.com/file/d/1eojL-nyyP82ibfBAkMnVEv8EYZv1WmjI/view?usp=sharing ] |
| 2 | Prueba de alcance | [https://drive.google.com/file/d/1RWU6h6_3Ew-EAPqKnh1gHjOFTaTsh2r1/view?usp=sharing ] |
| 3 | Prueba de alcance | [https://drive.google.com/file/d/1EtBsZZAdK4ozgaCgG7AU4bsAQK3aHxe2/view?usp=sharing ] |

