# Plate Scanner: real-time number plate recognition

## Project name
Plate Scanner: Real-Time Number Plate Recognition (ANPR)

## One-line summary
A web-based ANPR system that reads number plates from live cameras and recorded video, even from far highway angles and harsh sunlight.

## Description (for the LinkedIn "Projects" section, under 2,000 characters)

Plate Scanner is a real-time automatic number plate recognition (ANPR) system for highway and traffic cameras. It runs entirely on a standard CPU. A web console shows a video wall of up to 16 live cameras or recordings, each scanned independently.

Highlights:
• Distant plates: two-stage detection. YOLOv8 finds vehicles at 1280 px, then plates are searched inside full-resolution vehicle crops, so plates only 25–60 px wide can still be read.
• Fast OCR: a plate-specific recognizer (fast-plate-ocr, ONNX) reads a plate in about 8 ms. Swapping it in for EasyOCR read 3× more plates and roughly doubled the scan rate.
• Reliable results: SORT tracking plus character-by-character voting across frames, so one misread never wins. Duplicates are merged per vehicle.
• Any light: per-screen brightness, contrast, shadow and highlight controls, plus Sun, Shade, Dusk and Haze presets. They change what the model reads, not just the view.
• Plate formats: presets for the UK, Pakistan, India, UAE and EU, or custom templates. Misread characters are corrected by position (e.g. 0 → O).
• Operations: shift schedules save the plate report as CSV at every shift end. A review queue handles unclear readings, with optional local AI verification.
• Security: onboarding wizard, sign-in with email or user name, JWT access and refresh tokens in httpOnly cookies, Argon2 password hashing, admin and operator roles, and a MySQL database.

Tech: Python, FastAPI, WebSockets, YOLOv8 (Ultralytics) with OpenVINO, fast-plate-ocr / ONNX Runtime, OpenCV, SORT, React, Vite, MySQL, SQLAlchemy, JWT, Argon2.

## Skills to tag
Computer Vision · Deep Learning · Object Detection · YOLO · OCR · OpenVINO · Python · FastAPI · React.js · MySQL · JWT · REST APIs · WebSockets · Full-Stack Development

## LinkedIn post caption (to go with the poster or demo video)

Every plate, every lane. 🚗📷

I built Plate Scanner, a real-time number plate recognition system for highway cameras, where plates are tiny, far away and often in harsh sunlight.

What it does:
✅ Scans up to 16 cameras or videos at once in a web console
✅ Reads distant plates with two-stage detection (vehicle → plate) on full-resolution crops
✅ Plate-specific OCR at about 8 ms per plate: 3× more plates read than with a general OCR
✅ Corrects misreads using your region's plate format (UK, Pakistan, India, UAE, EU or custom)
✅ Light presets for sun, shade, dusk and haze
✅ Shift reports saved as CSV automatically
✅ Secure sign-in: JWT, Argon2, roles, MySQL

Built with Python, YOLOv8 + OpenVINO, fast-plate-ocr, SORT, FastAPI, React and MySQL. It all runs on a regular CPU.

Demo video below 👇 Feedback welcome!

#ComputerVision #DeepLearning #ANPR #YOLO #Python #React #FastAPI #OpenVINO #MachineLearning
