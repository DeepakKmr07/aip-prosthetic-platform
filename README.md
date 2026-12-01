# AiP — AI-Assisted Prosthetic Socket Design & CAM Platform

Human-in-the-loop Clinical Decision Support, Parametric 3D CAD Studio, ISO 10328 Structural Compiler, and EU MDR Annex XIII Dossier Generator built from the architecture in [ai_prosthetic_socket_architecture_explorer.html](ai_prosthetic_socket_architecture_explorer.html).

## Architecture (6 Decoupled Layers)

1. **Layer 01 — Ingestion & Case Store (`backend/app/routers/cases.py`, `mesh_io.py`, `mesh_repair.py`)**
   - Ingests real 3D scanner meshes (`.stl` ASCII/binary, `.obj`, `.ply`, `.aop`), validates watertightness/manifoldness, auto-repairs meter-to-millimeter scaling, caps open rims, and stores immutable baseline scans (`raw_up`) in local SQLite + filesystem storage.
   - Includes a calibrated Transtibial (`TT`) & Transfemoral (`TF`) anatomical limb generator for immediate testing.
2. **Layer 02 — Landmarking & Canonical Registration (`landmarks.py`, `registration.py`)**
   - Level-specific markers: TT (9 anatomical markers including MPT, Fibular Head, Tibial Crest, Popliteal Fossa) and TF (Type A/G/B system: Ischial Tuberosity, Greater Trochanter, Scarpa's Triangle, Brim Trimlines).
   - Automatic R-to-L mirroring, anatomical frame alignment, SVD + RBF landmark axial mapping, and surface projection onto a standardized **3,361-vertex (28 × 120, 3.0° grid + apex)** canonical reference mesh.
3. **Layer 03 — Hybrid AI Engine & Data Lab (`ml/rules_engine.py`, `ml/ssm_engine.py`, `ml/synthetic_data.py`)**
   - **Tier 0**: Transparent parametric clinical rules + Propositional Troubleshooting Logic.
   - **Tier 1 (9–15+ UP/RP pairs)**: Prosthetist-specific **PCA + Average Displacement Model (ADM)** with cross-validated error reporting against manual repeatability (`<= 3.60 mm` 95% V, `<= 2.87 mm` MPT zone).
   - **Tier 2 (150+ pairs / multi-site)**: **PCA + Bayesian Ridge Statistical Shape Model** predicting interpretable zone parameters and posterior uncertainty (`± mm`).
   - Built-in **Synthetic UP/RP Generator** and **Clinic Archive Pair Importer** (Rodin4D / Vorum / OMEGA exports).
4. **Layer 04 — Parametric 3D CAD Studio (`frontend/src/components/Viewport3D.jsx`, `rectification.py`)**
   - Interactive Three.js WebGL studio with displacement heatmaps (`Final RP vs UP` and `Clinician Delta vs AI`), 3D click-to-place landmarks, real-time named clinical zone sliders, 3D brush sculpt/smooth, periodic spline brim trimline editor, flexion/adduction alignment, and immutable clinician edit-delta logging.
5. **Layer 05 — Structural & CAM Compiler (`shell_compiler.py`, `regulatory/annex_xiii.py`)**
   - Enforces material-specific **ISO 10328** wall thickness rules (`PA12 >= 6.0 mm`, `FDM PLA >= 7.0 mm`, `Continuous CF >= 5.0 mm`, `CNC Foam Mold >= 3.0 mm`), filleted distal pyramid boss + 4 longitudinal reinforcement channels, adjustable panel travel stops, and mandatory clinician sign-off.
   - Compiles watertight printable **`.stl`** and **`.3mf`** packages alongside **EU MDR Article 2(3) & Annex XIII** custom-made device statements (HTML + JSON audit dossier).
6. **Layer 06 — Outcome & Active Learning Loop (`routers/outcomes.py`)**
   - Logs check/definitive Socket Comfort Scores (`SCS`), `PEQ`, wear hours, and follow-up 3D scans for longitudinal Auto-Align volume & perimeter drift (`> 3.53%` MDC alert), runs propositional troubleshooting, and promotes validated high-SCS clinician deltas back into the training corpus.

## Quick Start

### 1. Build Frontend Bundle
```bash
cd frontend
npm install
npm run build
```

### 2. Start Backend + Web App (Single Server)
```bash
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000` in your browser.

For live frontend HMR development:
```bash
# Terminal 1 (backend)
cd backend && uvicorn app.main:app --reload --port 8000
# Terminal 2 (frontend)
cd frontend && npm run dev
```

### 3. Run Automated Verification Suite
```bash
cd backend
python -m pytest -v
```

## Copyright
Copyright © 2026 **Deepak Kumar**. All rights reserved.

