# Cardiac Axes for 3D Slicer

Retrospective cardiac plane planning on isotropic cardiac CT, from anatomical landmarks.

MR plans the heart *before* acquiring it. 
CT acquires it once, with an **(near)isotropic voxel** and plans it *afterwards*, as many times as needed, from **reproducible landmarks**. Same definitions as US and MR (AHA, ASE, SCMR), views oriented like the MR console.

> **Research use only. Not a medical device.**

## How it works

Semi-automatic pipeline, in two steps:

1. **Landmarks.** One at a time, with a guided procedure: the slice views jump to where the next landmark is expected and the provisional planes update at every point. Or detected from a TotalSegmentator segmentation (`heartchambers_highres`) and then reviewed in the same procedure.
2. **Planes.** All the views of the group show up together, in a dedicated grid layout (2×2 standard, 3+2 advanced).

Two groups of planes, each with its own layout.

## Standard planes

Landmarks: ● LV apex, ● mitral valve centre (required to lock the vertical long axis), tricuspid centre, RV acute margin, aortic valve centre.

| Plane | Geometric rule |
|---|---|
| 2-chamber | Contains apex–mitral, perpendicular to the septum |
| 4-chamber | Contains apex–mitral + RV acute margin (fallback: tricuspid) |
| 3-chamber | Contains apex–mitral + aortic valve centre |
| Short axis | Perpendicular to apex–mitral, septum on the left. Adjustable slab to mimic the 6–8 mm MR slice |

## Advanced planes

Landmarks: ascending aorta, the 3 aortic cusp nadirs (right, left, non-coronary), pulmonary valve centre, pulmonary trunk; tricuspid centre for the RV inflow-outflow.

| Plane | Geometric rule |
|---|---|
| LVOT coronal | Orthogonal to the 3-chamber through the aortic valve, along the ascending aorta (without aorta: along apex–aortic valve) |
| Aortic annulus | Through the 3 nadirs, centred on their barycentre (SCCT, TAVI) |
| RVOT | Sagittal oblique containing the pulmonary valve -> pulmonary trunk axis (without trunk: pulmonary valve, apex, RV acute margin) |
| Pulmonary valve paraxial | Through the valve centre, perpendicular to the valve–trunk axis |
| RV inflow-outflow | Through tricuspid centre, pulmonary valve centre and apex (RV "3-chamber") |

The angles between planes are reported: useful for inter-operator variability.

## Requirements

- 3D Slicer 5.x
- [SlicerTotalSegmentator](https://github.com/lassoan/SlicerTotalSegmentator), only for automatic landmark detection. Manual placement needs nothing else.
- `scipy` is installed automatically the first time it is needed.

## Installation

1. Clone or download this repository.
2. In Slicer: **Edit → Application Settings → Modules → Additional module paths**.
3. Add the `CardiacAxes` folder.
4. Restart Slicer. The module is under **CardiacCT → Cardiac Axes**.

## Declared limits

- The planes are as good as the landmarks. Always review the points, especially the detected ones.
- The aortic cusp nadirs are manual: automatic detection does not cover them.
- Image quality, temporal resolution and dose depend on the acquisition, not on the software.

## References

Plane definitions follow:

- Cerqueira MD et al. Standardized myocardial segmentation and nomenclature. *Circulation* 2002;105:539–542.
- Kramer CM et al. Standardized CMR protocols: 2020 update. *J Cardiovasc Magn Reson* 2020;22:17.
- Blanke P et al. SCCT expert consensus on CT for TAVI/TAVR. *J Cardiovasc Comput Tomogr* 2019;13:1–20.

If you use Cardiac Axes, please also cite 3D Slicer (Fedorov A et al. *Magn Reson Imaging* 2012;30:1323–1341) and, for automatic detection, TotalSegmentator (Wasserthal J et al. *Radiol Artif Intell* 2023;5:e230024).

## Author

**Vittorio Censullo** (B.Sc, PgD.) · CdC Montevergine spa - Scientific Committee AITeRTC ETS

Main contributors: AITeRTC ETS

## License

[MIT](LICENSE)
