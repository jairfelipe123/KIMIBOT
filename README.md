<div align="center">

# 🎯 KIMIBOT

### Precision Color Detection Bot for Windows

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6?style=for-the-badge&logo=windows&logoColor=white)](https://microsoft.com)
[![OpenCV](https://img.shields.io/badge/OpenCV-4.x-5C3EE8?style=for-the-badge&logo=opencv&logoColor=white)](https://opencv.org)
[![License](https://img.shields.io/badge/License-MIT-00ffcc?style=for-the-badge)](LICENSE)

<br>

**Kimibot** es un bot de detección de color en tiempo real con una interfaz gráfica elegante y oscura.  
Escanea una región configurable de tu pantalla, detecta colores específicos mediante HSV,  
y ejecuta acciones automáticas como pulsaciones de teclas o clics del ratón con precisión milimétrica.

<br>

---

</div>

## ✨ Características

| Característica | Descripción |
|---|---|
| 🎨 **Presets de Color** | Red (Combat), Purple (Valorant), Yellow (High Vis), Green (Special) |
| 🔫 **Acciones Configurables** | Pulsación de tecla, clic izquierdo o clic derecho al detectar |
| 🎯 **Retículas Múltiples** | Crosshair, Circle, Dot, Square — cambiables en tiempo real |
| 📐 **Área de Detección Ajustable** | Control deslizante de 2px a 100px para precisión exacta |
| 🏃 **Bloqueo de Movimiento** | Deshabilita W, A, S, D automáticamente al detectar color |
| 💥 **Modo Ráfaga** | Ciclo de 0.5s de acción + 1.0s de pausa |
| 🖱️ **Tracking de Mouse** | Seguimiento automático del centroide del color detectado |
| 🔒 **Bloqueo de Retícula** | Fija la retícula en posición con click-through activado |
| 📏 **Soporte Multi-DPI** | Compatible con escalas de pantalla 100%, 125%, 150%, 175%, 200% |
| ⚡ **Ultra Bajo Latencia** | Ciclo de escaneo de 2ms usando `mss` + `numpy` |

---

## 🖥️ Interfaz

```
┌──────────────────────────────────┐
│           KIMIBOT                │
│──────────────────────────────────│
│  Scale: [1.0 ▼]    [🔓 UNLOCKED]│
│                                  │
│  Target Enemy Color:             │
│  [Red (Combat) ▼]               │
│                                  │
│  Re-fire Delay (s): ──●──────── │
│                                  │
│  Tracking Strength:              │
│  Multiplier: ────●────────────── │
│                                  │
│  Action On Detect: [Key ▼]      │
│  Trigger Key: [f]               │
│                                  │
│  Reticle Type: [Crosshair ▼]    │
│  Detection Area Size (px): ──●── │
│                                  │
│  ☑ Show Visual Reticle           │
│  ☑ Disable Mvmt (W,A,S,D)       │
│  ☐ Burst Mode                   │
│                                  │
│  ┌──────────────────────────┐   │
│  │    ACTIVATE SYSTEM       │   │
│  └──────────────────────────┘   │
│         ● SYSTEM READY          │
└──────────────────────────────────┘
```

---

## 🚀 Instalación

### Opción 1: Ejecutable (Recomendado)

1. Descarga `Kimibot.exe` desde [Releases](../../releases)
2. Ejecuta como **Administrador** (requerido para `pydirectinput` y `keyboard`)
3. ¡Listo!

### Opción 2: Desde el código fuente

```bash
# 1. Clona el repositorio
git clone https://github.com/jairfelipe123/KIMIBOT.git
cd KIMIBOT/KIMIBOT

# 2. Instala las dependencias
pip install -r requirements.txt

# 3. Ejecuta (como Administrador)
python main.py
```

### Compilar el ejecutable

```bash
cd KIMIBOT
python -m PyInstaller Kimibot.spec --clean
# El .exe se genera en: dist/Kimibot.exe
```

---

## 📖 Guía de Uso

### 1. Configurar la Escala de Pantalla
Si tu Windows usa un escalado diferente al 100%, ajusta el valor de **Scale** para que coincida (ej: `1.25` para 125%).

### 2. Elegir el Color Objetivo
Selecciona el preset de color que corresponda al objetivo que quieres detectar:

| Preset | Uso recomendado | Rango HSV |
|---|---|---|
| 🔴 Red (Combat) | Enemigos con outline rojo | H: 0-10, S: 150-255, V: 150-255 |
| 🟣 Purple (Valorant) | Outlines morados de Valorant | H: 140-160, S: 100-255, V: 100-255 |
| 🟡 Yellow (High Vis) | Marcadores amarillos | H: 25-35, S: 100-255, V: 100-255 |
| 🟢 Green (Special) | Objetivos verdes | H: 50-70, S: 100-255, V: 100-255 |

### 3. Posicionar la Retícula
- **Arrastra** la retícula verde a la posición deseada en tu pantalla
- El **cuadro blanco** dentro de la retícula muestra exactamente el área que se escanea
- Ajusta el tamaño con el slider **Detection Area Size**
- Usa **🔒 LOCK** para fijar la posición y activar click-through

### 4. Configurar la Acción
- **Key**: Presiona la tecla configurada (por defecto `F`)
- **Left Click**: Ejecuta un clic izquierdo
- **Right Click**: Ejecuta un clic derecho

### 5. Ajustes Avanzados
- **Re-fire Delay**: Tiempo entre acciones repetidas (0.01s - 0.5s)
- **Tracking Strength**: Velocidad del seguimiento automático del mouse (0 = desactivado)
- **Disable Mvmt**: Bloquea W, A, S, D al detectar para máxima precisión
- **Burst Mode**: Alterna entre 0.5s de acción y 1.0s de pausa

### 6. ¡Activar!
Presiona **ACTIVATE SYSTEM** para iniciar la detección.

---

## ⚙️ Cómo Funciona

```
┌─────────────┐     ┌──────────────┐     ┌────────────────┐
│  Captura de  │────▶│  Conversión  │────▶│  Máscara HSV   │
│  Pantalla    │     │  BGR → HSV   │     │  cv2.inRange() │
│  (mss)       │     │  (OpenCV)    │     │                │
└─────────────┘     └──────────────┘     └───────┬────────┘
                                                  │
                                          ¿Color detectado?
                                           │           │
                                          SÍ          NO
                                           │           │
                                           ▼           ▼
                                    ┌──────────┐  ┌──────────┐
                                    │ Calcular │  │  Reset   │
                                    │ centroide│  │  burst   │
                                    │ + mover  │  │  timer   │
                                    │ mouse    │  └──────────┘
                                    └────┬─────┘
                                         │
                                         ▼
                                  ┌──────────────┐
                                  │   Ejecutar   │
                                  │   acción     │
                                  │ (key/click)  │
                                  └──────────────┘
```

El bot opera en un ciclo ultra-rápido de **2ms** usando `mss` para capturas de pantalla directas y `numpy` + `OpenCV` para procesamiento HSV con rendimiento nativo.

---

## 📦 Dependencias

| Paquete | Uso |
|---|---|
| `mss` | Captura de pantalla de alto rendimiento |
| `numpy` | Procesamiento de arrays para imágenes |
| `opencv-python` | Conversión de color y detección HSV |
| `pydirectinput` | Simulación de inputs DirectInput (compatible con juegos) |
| `keyboard` | Bloqueo/desbloqueo global de teclas |
| `pyinstaller` | Compilación a ejecutable standalone |

---

## ⚠️ Notas Importantes

- **Se requieren permisos de Administrador** para que `pydirectinput` y `keyboard` funcionen correctamente con juegos y aplicaciones en pantalla completa.
- La retícula es una ventana overlay transparente con **always-on-top**, visible sobre cualquier aplicación.
- Cuando la retícula está **bloqueada**, los clics pasan a través de ella (click-through via Win32 API).
- El cuadro blanco de la retícula es solo visual — **no interfiere** con la detección de colores.

---

## 🛠️ Tecnologías

- **Python 3.10+**
- **Tkinter** — Interfaz gráfica nativa
- **OpenCV** — Procesamiento de visión por computadora
- **mss** — Captura de pantalla de bajo nivel
- **pydirectinput** — Input a nivel de driver DirectInput
- **Win32 API** — Transparencia, click-through, DPI awareness

---

<div align="center">

**Hecho con 💚 por [jairfelipe123](https://github.com/jairfelipe123)**

</div>
