# MorphStudio 🎨

Interaktív képmorphing alkalmazás PySide6 alapon.

## Funkciók

- **Horgánypontok** – igazítási referenciák (piros ⊕), azonnali drag
- **Kézzel rakott pontpárok** – egyedi pontok, TPS-alapú ellenpár-javaslat
- **Polyline eszköz** – töröttvonal, Enter/dupla klikk lezárás
- **Görbe eszköz** – freehand görbeszegmensek, valós idejű ellenpár-előnézet
- **Auto-illesztés** – SIFT / ORB automatikus pontpárosítás (opcionálisan DISK+LightGlue)
- **Morph előnézet** – valós idejű warp csúszkával
- **Undo / Redo** – 50 lépéses előzmény

## Telepítés

```bash
pip install -r requirements.txt
```

### Opcionális: LightGlue (GPU-s auto-illesztéshez)

```bash
pip install torch torchvision
pip install git+https://github.com/cvg/LightGlue.git
```

## Indítás

```bash
python main.py
```

## Projekt struktúra

```
morphing_project/
├── main.py                    # Belépési pont
├── requirements.txt
├── core/
│   ├── alignment.py           # Hasonlósági transzformáció (SimilarityAligner)
│   ├── auto_matcher.py        # SIFT/ORB/LightGlue auto-illesztés
│   ├── image_processor.py     # Képkezelés
│   └── warp_engine.py         # RBF warp (TPS)
├── gui/
│   ├── main_window.py         # Főablak, eszköztár, koordináció
│   ├── canvas_widget.py       # Interaktív képpanel (zoom, drag, rajzolás)
│   ├── point_pair_manager.py  # Pontpár adatmodell + CRUD + undo/redo
│   ├── auto_match_dialog.py   # Auto-illesztés dialógus
│   ├── wizard.py              # Képbetöltő varázsló
│   └── styles.py              # Neon dark téma
└── utils/
    └── helpers.py
```

## Licenc

MIT
