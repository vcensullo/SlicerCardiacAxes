import numpy as np
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *


#
# CardiacAxes
#

class CardiacAxes(ScriptedLoadableModule):

  def __init__(self, parent):
    ScriptedLoadableModule.__init__(self, parent)
    self.parent.title = "Cardiac Axes"
    self.parent.categories = ["CardiacCT"]
    self.parent.dependencies = []
    self.parent.contributors = ["Vittorio Censullo, AITeRTC"]
    self.parent.helpText = """
    Retrospective cardiac plane planning on isotropic cardiac CT, from anatomical landmarks.<br>
    <b>Standard planes</b>: 4-chamber, 2-chamber, 3-chamber and short axis.<br>
    <b>Advanced planes</b>: LVOT, aortic annulus (three cusp nadirs), RVOT, pulmonary valve en face and RV inflow-outflow.<br>
    Landmarks are placed with a guided procedure (one at a time, the slice views jump to where the next
    landmark is expected) or detected from a chamber segmentation (TotalSegmentator heartchambers_highres)
    and then reviewed. Plane definitions follow AHA (2002), SCMR (2020) and SCCT TAVI (2019) conventions.
    """
    self.parent.acknowledgementText = """
    Part of the Cardiac CT extension. Research use only, not a medical device.
    """


#
# CardiacAxesWidget
#

class CardiacAxesWidget(ScriptedLoadableModuleWidget):

  def setup(self):
    ScriptedLoadableModuleWidget.setup(self)

    self.logic = CardiacAxesLogic()
    self.currentLandmarks = None
    self._lastViewsExtraInfo = ""
    self._landmarkObservers = []
    self._pendingLandmark = None
    self._updatingLandmarks = False
    self._guideKeys = None    # landmark keys of the running guided procedure (None = not running)
    self._guideIndex = 0

    # ----------------------------------------------------------------- Input
    inputButton = ctk.ctkCollapsibleButton()
    inputButton.text = "Input"
    self.layout.addWidget(inputButton)
    inputLayout = qt.QFormLayout(inputButton)

    self.segmentationSelector = slicer.qMRMLNodeComboBox()
    self.segmentationSelector.nodeTypes = ["vtkMRMLSegmentationNode"]
    self.segmentationSelector.selectNodeUponCreation = True
    self.segmentationSelector.addEnabled = False
    self.segmentationSelector.removeEnabled = False
    self.segmentationSelector.noneEnabled = True
    self.segmentationSelector.setMRMLScene(slicer.mrmlScene)
    self.segmentationSelector.setToolTip("Optional chamber segmentation, used to detect the landmarks automatically")
    inputLayout.addRow("Segmentation (optional): ", self.segmentationSelector)

    self.detectButton = qt.QPushButton("Detect landmarks from segmentation")
    self.detectButton.toolTip = ("Finds valve centers, apex and RV acute margin from the segmented chambers. "
                                 "Review them afterwards with the guided procedure.")
    inputLayout.addRow(self.detectButton)

    namesGroupBox = ctk.ctkCollapsibleGroupBox()
    namesGroupBox.title = "Segment names (advanced)"
    namesGroupBox.collapsed = True
    inputLayout.addRow(namesGroupBox)
    namesLayout = qt.QFormLayout(namesGroupBox)
    self.leftVentricleNameEdit = qt.QLineEdit("left ventricle of heart")
    self.rightVentricleNameEdit = qt.QLineEdit("right ventricle of heart")
    namesLayout.addRow("Left ventricle:", self.leftVentricleNameEdit)
    namesLayout.addRow("Right ventricle:", self.rightVentricleNameEdit)
    namesLayout.addRow(qt.QLabel("Atria, aorta and pulmonary artery are matched by name."))

    self.landmarksSelector = slicer.qMRMLNodeComboBox()
    self.landmarksSelector.nodeTypes = ["vtkMRMLMarkupsFiducialNode"]
    self.landmarksSelector.selectNodeUponCreation = True
    self.landmarksSelector.addEnabled = True
    self.landmarksSelector.renameEnabled = True
    self.landmarksSelector.removeEnabled = False
    self.landmarksSelector.noneEnabled = True
    self.landmarksSelector.setMRMLScene(slicer.mrmlScene)
    self.landmarksSelector.setToolTip("Point list holding the cardiac landmarks (created when needed)")
    inputLayout.addRow("Landmarks: ", self.landmarksSelector)

    # ----------------------------------------------------------------- Planes
    planesButton = ctk.ctkCollapsibleButton()
    planesButton.text = "Planes"
    self.layout.addWidget(planesButton)
    planesLayout = qt.QFormLayout(planesButton)

    self.viewGroupSelector = qt.QComboBox()
    self.viewGroupSelector.addItem("Standard: 4CH, 2CH, 3CH, short axis", "standard")
    self.viewGroupSelector.addItem("Advanced: LVOT, aortic annulus, RVOT, pulmonary valve, RV in-outflow", "advanced")
    self.viewGroupSelector.setToolTip("Each group has its own landmarks and its own view layout")
    planesLayout.addRow("Plane group: ", self.viewGroupSelector)

    # Guided procedure
    guideButtonsWidget = qt.QWidget()
    guideButtonsLayout = qt.QHBoxLayout(guideButtonsWidget)
    guideButtonsLayout.setContentsMargins(0, 0, 0, 0)
    self.startGuideButton = qt.QPushButton("▶ Start guided placement")
    self.startGuideButton.toolTip = ("Asks for the landmarks of the selected group one at a time. Slice views jump "
                                     "to where each landmark is expected; existing points can be kept or re-placed.")
    self.backGuideButton = qt.QPushButton("◀ Back")
    self.nextGuideButton = qt.QPushButton("Skip")
    self.stopGuideButton = qt.QPushButton("Stop")
    for button in (self.startGuideButton, self.backGuideButton, self.nextGuideButton, self.stopGuideButton):
        guideButtonsLayout.addWidget(button)
    planesLayout.addRow(guideButtonsWidget)

    self.guideStatusLabel = qt.QLabel("")
    self.guideStatusLabel.wordWrap = True
    planesLayout.addRow(self.guideStatusLabel)

    # Individual landmark buttons (one grid per group, only the selected one is visible)
    manualGroupBox = ctk.ctkCollapsibleGroupBox()
    manualGroupBox.title = "Place a single landmark"
    manualGroupBox.collapsed = True
    planesLayout.addRow(manualGroupBox)
    manualLayout = qt.QVBoxLayout(manualGroupBox)
    self._landmarkButtonGroups = {}
    for group, keys in CardiacAxesLogic.LANDMARK_GROUPS.items():
        groupWidget = qt.QWidget()
        groupLayout = qt.QGridLayout(groupWidget)
        groupLayout.setContentsMargins(0, 0, 0, 0)
        for i, key in enumerate(keys):
            required = key in CardiacAxesLogic.REQUIRED_LANDMARKS
            button = qt.QPushButton(("● " if required else "") + CardiacAxesLogic.LANDMARK_LABELS[key])
            button.toolTip = CardiacAxesLogic.LANDMARK_HINTS[key] + " Click, then click on the image."
            button.connect('clicked(bool)', lambda checked, k=key: self.onPlaceLandmark(k))
            groupLayout.addWidget(button, i // 2, i % 2)
        manualLayout.addWidget(groupWidget)
        self._landmarkButtonGroups[group] = groupWidget
    manualLayout.addWidget(qt.QLabel("● = required"))

    self.liveUpdateViewsCheckBox = qt.QCheckBox("Update views when a landmark is moved")
    self.liveUpdateViewsCheckBox.checked = True
    planesLayout.addRow(self.liveUpdateViewsCheckBox)

    viewsButtonsWidget = qt.QWidget()
    viewsButtonsLayout = qt.QHBoxLayout(viewsButtonsWidget)
    viewsButtonsLayout.setContentsMargins(0, 0, 0, 0)
    self.showViewsButton = qt.QPushButton("Show views")
    self.showViewsButton.toolTip = "Computes the planes of the selected group from the landmarks and shows them"
    self.restoreLayoutButton = qt.QPushButton("Restore Four-Up layout")
    viewsButtonsLayout.addWidget(self.showViewsButton)
    viewsButtonsLayout.addWidget(self.restoreLayoutButton)
    planesLayout.addRow(viewsButtonsWidget)

    self.viewsInfoLabel = qt.QLabel("")
    self.viewsInfoLabel.wordWrap = True
    planesLayout.addRow(self.viewsInfoLabel)

    # ----------------------------------------------------------------- Display
    displayButton = ctk.ctkCollapsibleButton()
    displayButton.text = "Display"
    displayButton.collapsed = True
    self.layout.addWidget(displayButton)
    displayLayout = qt.QFormLayout(displayButton)

    self.viewConventionSelector = qt.QComboBox()
    self.viewConventionSelector.addItem("MR console style (closest standard plane)", "scanner")
    self.viewConventionSelector.addItem("Apex up (apical echo style)", "apical")
    self.viewConventionSelector.setToolTip("On-screen orientation of the long-axis views")
    displayLayout.addRow("Orientation: ", self.viewConventionSelector)

    self.fourChamberRefSelector = qt.QComboBox()
    self.fourChamberRefSelector.addItem("RV acute margin (SCMR)", "acute")
    self.fourChamberRefSelector.addItem("Tricuspid valve center", "tv")
    self.fourChamberRefSelector.setToolTip("Third point (besides apex and mitral valve) fixing the 4CH rotation; "
                                           "it also orients 2CH and short axis")
    displayLayout.addRow("4CH reference: ", self.fourChamberRefSelector)

    self.slabThicknessSpinBox = qt.QDoubleSpinBox()
    self.slabThicknessSpinBox.minimum = 0.0
    self.slabThicknessSpinBox.maximum = 20.0
    self.slabThicknessSpinBox.singleStep = 1.0
    self.slabThicknessSpinBox.value = 0.0
    self.slabThicknessSpinBox.suffix = " mm"
    self.slabThicknessSpinBox.setToolTip("Mean slab thickness. 0 = off; 6-8 mm mimics cine MR slice thickness")
    displayLayout.addRow("Slab thickness: ", self.slabThicknessSpinBox)

    self.layout.addStretch(1)

    # ----------------------------------------------------------------- connections
    self.segmentationSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.updateButtonStates)
    self.landmarksSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onLandmarksNodeChanged)
    self.viewGroupSelector.currentIndexChanged.connect(self.onViewGroupChanged)
    self.fourChamberRefSelector.currentIndexChanged.connect(self._refreshViewsIfShown)
    self.viewConventionSelector.currentIndexChanged.connect(self._refreshViewsIfShown)
    self.slabThicknessSpinBox.valueChanged.connect(self._refreshViewsIfShown)
    self.detectButton.connect('clicked(bool)', self.onDetectLandmarks)
    self.startGuideButton.connect('clicked(bool)', self.onStartGuide)
    self.backGuideButton.connect('clicked(bool)', self.onGuideBack)
    self.nextGuideButton.connect('clicked(bool)', self.onGuideNext)
    self.stopGuideButton.connect('clicked(bool)', self.onStopGuide)
    self.showViewsButton.connect('clicked(bool)', lambda checked: self._updateViewsFromLandmarks(showErrors=True))
    self.restoreLayoutButton.connect('clicked(bool)', self.onRestoreLayout)

    self.onLandmarksNodeChanged(self.landmarksSelector.currentNode())
    self.updateButtonStates()

  def cleanup(self):
    self._removeLandmarkObservers()

  def updateButtonStates(self, *args):
    self.detectButton.enabled = self.segmentationSelector.currentNode() is not None
    for group, widget in self._landmarkButtonGroups.items():
        widget.setVisible(group == self.viewGroupSelector.currentData)
    self._updateGuideUi()

  # ------------------------------------------------------------------ views

  def onDetectLandmarks(self):
    """Detects the landmarks from the segmentation, stores them as points and shows the views"""
    segNode = self.segmentationSelector.currentNode()
    if not segNode:
        return
    slicer.app.setOverrideCursor(qt.Qt.WaitCursor)
    try:
        landmarks = self.logic.computeLandmarks(segNode, self.leftVentricleNameEdit.text,
                                                self.rightVentricleNameEdit.text)
        segmentation = segNode.GetSegmentation()
        found = []
        for role, label in [("lv", "LV"), ("rv", "RV"), ("la", "LA"), ("ra", "RA"), ("aorta", "Aorta"), ("pa", "PA")]:
            segId = landmarks["segmentIds"][role]
            found.append(f"{label}: {segmentation.GetSegment(segId).GetName() if segId else '—'}")
        self._updatingLandmarks = True
        try:
            self.logic.landmarksToMarkups(landmarks, self._getOrCreateLandmarksNode())
        finally:
            self._updatingLandmarks = False
        self._showViews(landmarks, "Segments used – " + ", ".join(found))
    except Exception as e:
        import traceback
        traceback.print_exc()
        qt.QMessageBox.critical(None, "Error", f"Landmark detection failed:\n{str(e)}")
    finally:
        slicer.app.restoreOverrideCursor()

  def onViewGroupChanged(self, *args):
    if self._guideKeys is not None:
        self.onStopGuide()
    self.updateButtonStates()
    self._refreshViewsIfShown()

  def _refreshViewsIfShown(self, *args):
    if self.currentLandmarks is not None:
        self._showViews(self.currentLandmarks, self._lastViewsExtraInfo)

  def _showViews(self, landmarks, extraInfo=""):
    group = self.viewGroupSelector.currentData
    views = self.logic.computeViews(landmarks, self.viewConventionSelector.currentData,
                                    self.fourChamberRefSelector.currentData)
    if not any(name in views for name in self.logic.VIEW_GROUPS[group]):
        group = "standard"   # e.g. advanced guide before its landmarks exist: never show an empty layout
    self.logic.showViews(views, landmarks, self.slabThicknessSpinBox.value, group=group)
    self._lastViewsExtraInfo = extraInfo
    info = (f"Long axis: {landmarks['axisMethod']} (length {landmarks['lvLength']:.1f} mm)\n"
            f"4CH rotation: {landmarks.get('fourChamberRefUsed', '-')}")
    if landmarks.get("planeAngles"):
        info += "\nAngles between planes: " + ", ".join(f"{k} {v:.0f}°" for k, v in landmarks["planeAngles"].items())
    missing = [self.logic.VIEW_LABELS[n] for n in self.logic.VIEW_GROUPS[group] if n not in views]
    if missing:
        info += "\nNot available: " + ", ".join(missing)
    for warning in landmarks.get("viewWarnings", []) + landmarks["notes"]:
        info += "\n⚠ " + warning
    if extraInfo:
        info += "\n" + extraInfo
    self.viewsInfoLabel.text = info
    self.currentLandmarks = landmarks

  def _updateViewsFromLandmarks(self, showErrors=False):
    """Recomputes the views from the selected landmarks node"""
    node = self.landmarksSelector.currentNode()
    try:
        if not node:
            raise ValueError("No landmarks yet: place at least the LV apex and the mitral valve center.")
        self._showViews(self.logic.landmarksFromMarkups(node), f"Landmarks: {node.GetName()}")
    except Exception as e:
        if showErrors:
            qt.QMessageBox.warning(None, "Warning", str(e))
        else:
            self.viewsInfoLabel.text = f"⚠ {str(e)}"

  def onRestoreLayout(self):
    slicer.app.layoutManager().setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)

  # ------------------------------------------------------------------ landmark placement

  def _getOrCreateLandmarksNode(self):
    node = self.landmarksSelector.currentNode()
    if not node:
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsFiducialNode", "Cardiac landmarks")
        self.landmarksSelector.setCurrentNode(node)
    return node

  def onPlaceLandmark(self, key):
    """Starts placing a landmark. An existing point with the same label is replaced only once the new one is placed."""
    node = self._getOrCreateLandmarksNode()
    self._pendingLandmark = key
    selectionNode = slicer.app.applicationLogic().GetSelectionNode()
    selectionNode.SetReferenceActivePlaceNodeClassName("vtkMRMLMarkupsFiducialNode")
    selectionNode.SetActivePlaceNodeID(node.GetID())
    interactionNode = slicer.app.applicationLogic().GetInteractionNode()
    interactionNode.SetPlaceModePersistence(0)
    interactionNode.SetCurrentInteractionMode(slicer.vtkMRMLInteractionNode.Place)
    slicer.util.showStatusMessage(f"Click on the image to place: {self.logic.LANDMARK_LABELS[key]}", 5000)

  def onLandmarksNodeChanged(self, node):
    self._removeLandmarkObservers()
    if node:
        self._landmarkObservers = [
            (node, node.AddObserver(slicer.vtkMRMLMarkupsNode.PointPositionDefinedEvent, self.onLandmarkPointDefined)),
            (node, node.AddObserver(slicer.vtkMRMLMarkupsNode.PointEndInteractionEvent, self.onLandmarkMoved)),
        ]

  def _removeLandmarkObservers(self):
    for node, tag in self._landmarkObservers:
        node.RemoveObserver(tag)
    self._landmarkObservers = []

  def onLandmarkPointDefined(self, caller, event):
    """Labels the point just placed with the pending landmark and removes the previous point with that label"""
    if self._updatingLandmarks or not self._pendingLandmark:
        return
    key = self._pendingLandmark
    self._pendingLandmark = None
    label = self.logic.LANDMARK_LABELS[key]
    newIndex = caller.GetNumberOfControlPoints() - 1
    if newIndex < 0:
        return
    self._updatingLandmarks = True
    try:
        caller.SetNthControlPointLabel(newIndex, label)
        for i in reversed(range(newIndex)):
            if caller.GetNthControlPointLabel(i) == label:
                caller.RemoveNthControlPoint(i)
    finally:
        self._updatingLandmarks = False
    if self._guideKeys is not None and self._guideKeys[self._guideIndex] == key:
        # Deferred: Slicer must finish the current placement before place mode is started again
        qt.QTimer.singleShot(0, self.onGuideNext)
        return
    self.onLandmarkMoved(caller, event)

  def onLandmarkMoved(self, caller, event):
    if self._updatingLandmarks or not self.liveUpdateViewsCheckBox.checked:
        return
    if self.logic.landmarksFromMarkups(caller, required=False) is not None:
        self._updateViewsFromLandmarks(showErrors=False)
    if self._guideKeys is not None:
        self._updateGuideUi()

  # ------------------------------------------------------------------ guided procedure

  def onStartGuide(self):
    group = self.viewGroupSelector.currentData
    positions = self.logic.markupPositions(self._getOrCreateLandmarksNode())
    self._guideKeys = self.logic.guideSequence(group, positions)
    self._guideIndex = 0
    self._guideShowStep()

  def onGuideNext(self):
    """Keep the current landmark (or skip it if optional) and move on"""
    if self._guideKeys is None:
        return
    self._guideIndex += 1
    if self._guideIndex >= len(self._guideKeys):
        self._finishGuide()
    else:
        self._guideShowStep()

  def onGuideBack(self):
    if self._guideKeys is not None and self._guideIndex > 0:
        self._guideIndex -= 1
        self._guideShowStep()

  def onStopGuide(self):
    self._guideKeys = None
    self._pendingLandmark = None
    slicer.app.applicationLogic().GetInteractionNode().SetCurrentInteractionMode(
        slicer.vtkMRMLInteractionNode.ViewTransform)
    self._updateGuideUi()

  def _finishGuide(self):
    self.onStopGuide()
    self._updateViewsFromLandmarks(showErrors=True)
    self.guideStatusLabel.text = "Guided placement completed: all views of the group are shown."

  def _guideShowStep(self):
    """Shows the provisional views (once apex and mitral valve exist), jumps to the expected position, starts placement"""
    key = self._guideKeys[self._guideIndex]
    positions = self.logic.markupPositions(self._getOrCreateLandmarksNode())
    if all(k in positions for k in self.logic.REQUIRED_LANDMARKS):
        self._updateViewsFromLandmarks(showErrors=False)
    target = self.logic.guideTarget(key, positions)
    if target is not None:
        slicer.modules.markups.logic().JumpSlicesToLocation(*target, True)
    self._updateGuideUi()
    self.onPlaceLandmark(key)

  def _updateGuideUi(self):
    running = self._guideKeys is not None
    self.startGuideButton.enabled = not running
    self.stopGuideButton.enabled = running
    self.backGuideButton.enabled = running and self._guideIndex > 0
    if not running:
        self.nextGuideButton.enabled = False
        self.nextGuideButton.text = "Skip"
        return
    key = self._guideKeys[self._guideIndex]
    node = self.landmarksSelector.currentNode()
    positions = self.logic.markupPositions(node) if node else {}
    exists = key in positions
    self.nextGuideButton.text = "Keep ✓" if exists else "Skip"
    self.nextGuideButton.enabled = exists or key not in self.logic.REQUIRED_LANDMARKS
    self.nextGuideButton.toolTip = ("Keep the existing point and go on" if exists
                                    else "Required landmark: it cannot be skipped" if not self.nextGuideButton.enabled
                                    else "Skip this optional landmark")
    steps = []
    for i, k in enumerate(self._guideKeys):
        mark = "▶" if i == self._guideIndex else ("✓" if k in positions else "○")
        name = self.logic.LANDMARK_LABELS[k] + (" ●" if k in self.logic.REQUIRED_LANDMARKS else "")
        steps.append(f"<b>{mark} {name}</b>" if i == self._guideIndex else f"{mark} {name}")
    action = "Click to re-place it, or Keep." if exists else "Click on the image to place it."
    self.guideStatusLabel.text = (f"Step {self._guideIndex + 1}/{len(self._guideKeys)}: "
                                  f"<b>{self.logic.LANDMARK_LABELS[key]}</b> – {self.logic.LANDMARK_HINTS[key]} "
                                  f"{action}<br>" + " · ".join(steps))


#
# CardiacAxesLogic
#

class CardiacAxesLogic(ScriptedLoadableModuleLogic):
  """
  Cardiac planes from landmarks (RAS coordinates).
    Standard: 4CH (apex, mitral valve, RV acute margin or tricuspid valve), 2CH (perpendicular to the septum),
              3CH (apex, mitral valve, aortic valve), short axis (perpendicular to the long axis).
    Advanced: LVOT (orthogonal to 3CH through the aortic valve, along the ascending aorta or apex-AV), aortic annulus
              (the three cusp nadirs), RVOT (sagittal oblique along pulmonary valve -> main PA), pulmonary valve
              en face (perpendicular to the valve-to-main-PA axis), RV inflow-outflow (tricuspid valve, pulmonary
              valve, apex).
  Landmarks can also be detected from a chamber segmentation (TotalSegmentator heartchambers_highres).
  """

  VIEW_GROUPS = {"standard": ["CardiacCT4C", "CardiacCT2C", "CardiacCT3C", "CardiacCTSA"],
                 "advanced": ["CardiacCTLVOT", "CardiacCTAnnulus", "CardiacCTRVOT", "CardiacCTPV", "CardiacCTRVIO"]}
  VIEW_NAMES = VIEW_GROUPS["standard"] + VIEW_GROUPS["advanced"]
  VIEW_LABELS = {"CardiacCT4C": "4CH", "CardiacCT2C": "2CH", "CardiacCT3C": "3CH", "CardiacCTSA": "SA",
                 "CardiacCTLVOT": "LVOT", "CardiacCTAnnulus": "Aortic annulus", "CardiacCTRVOT": "RVOT",
                 "CardiacCTPV": "Pulmonary valve", "CardiacCTRVIO": "RV in-outflow"}
  VIEW_COLORS = {"CardiacCT4C": "#E8A33D", "CardiacCT2C": "#4FA3E0", "CardiacCT3C": "#6CC070", "CardiacCTSA": "#C77DD6",
                 "CardiacCTLVOT": "#E06666", "CardiacCTAnnulus": "#D98AB3", "CardiacCTRVOT": "#5FC9C0",
                 "CardiacCTPV": "#F2D45C", "CardiacCTRVIO": "#7FA7F0"}
  LAYOUT_IDS = {"standard": 50101, "advanced": 50102}

  LANDMARK_LABELS = {
      "apex": "LV apex",
      "mv": "Mitral valve center",
      "tv": "Tricuspid valve center",
      "rva": "RV acute margin",
      "av": "Aortic valve center",
      "aao": "Ascending aorta",
      "rcc": "Right coronary cusp nadir",
      "lcc": "Left coronary cusp nadir",
      "ncc": "Non-coronary cusp nadir",
      "pv": "Pulmonary valve center",
      "mpa": "Main pulmonary artery",
  }
  LANDMARK_HINTS = {
      "apex": "Endocardial apex of the left ventricle, the most distal point of the LV cavity.",
      "mv": "Center of the mitral annulus, midway between the two hinge points.",
      "tv": "Center of the tricuspid annulus (best seen in the 4CH view).",
      "rva": "Junction of RV free wall and diaphragmatic wall, on the mid-ventricular short axis (SA view). "
             "SCMR reference for the 4CH rotation.",
      "av": "Center of the aortic annulus (3CH or coronal view).",
      "aao": "Center of the ascending aorta, about 2-3 cm above the aortic valve.",
      "rcc": "Lowest hinge point of the right coronary cusp (rotate around the valve in LVOT/3CH).",
      "lcc": "Lowest hinge point of the left coronary cusp.",
      "ncc": "Lowest hinge point of the non-coronary cusp.",
      "pv": "Center of the pulmonary annulus.",
      "mpa": "Center of the main pulmonary artery, about 2 cm above the pulmonary valve.",
  }
  REQUIRED_LANDMARKS = ("apex", "mv")
  LANDMARK_GROUPS = {"standard": ["apex", "mv", "tv", "rva", "av"],
                     "advanced": ["aao", "rcc", "lcc", "ncc", "pv", "mpa"]}
  # Where the slice views jump when a landmark is not placed yet: first available of these landmarks
  GUIDE_TARGET_FROM = {"tv": ["mv"], "av": ["mv"], "aao": ["av", "mv"], "rcc": ["av", "mv"], "lcc": ["av", "mv"],
                       "ncc": ["av", "mv"], "pv": ["av", "tv", "mv"], "mpa": ["pv", "av"]}

  # Keyword groups: a segment matches a role if its name contains all words of one group
  SEGMENT_KEYWORDS = {
      "lv": [["left", "ventricle"], ["ventricle_left"]],
      "rv": [["right", "ventricle"], ["ventricle_right"]],
      "la": [["left", "atri"], ["atrium_left"]],
      "ra": [["right", "atri"], ["atrium_right"]],
      "aorta": [["aorta"]],
      "pa": [["pulmonary", "arter"], ["pulmonary_artery"]],
  }

  ANTERIOR = np.array([0.0, 1.0, 0.0])
  SUPERIOR = np.array([0.0, 0.0, 1.0])
  # Typical base-to-apex direction (left, anterior, inferior), fallback only
  TYPICAL_APEX_DIR = np.array([-1.0, 1.0, -1.0]) / np.sqrt(3.0)

  def __init__(self):
    ScriptedLoadableModuleLogic.__init__(self)

  # ------------------------------------------------------------------ geometry helpers

  @staticmethod
  def _normalize(v):
    n = np.linalg.norm(v)
    if n < 1e-9:
        raise ValueError("Degenerate vector while computing the cardiac planes")
    return v / n

  def _perpendicularTo(self, v, axis):
    """Component of v perpendicular to axis (normalized)"""
    return self._normalize(v - np.dot(v, axis) * axis)

  # ------------------------------------------------------------------ segmentation-based landmarks

  def findSegmentId(self, segmentationNode, role, preferredName=None):
    segmentation = segmentationNode.GetSegmentation()
    if preferredName:
        segId = segmentation.GetSegmentIdBySegmentName(preferredName)
        if segId:
            return segId
    for i in range(segmentation.GetNumberOfSegments()):
        segId = segmentation.GetNthSegmentID(i)
        name = segmentation.GetSegment(segId).GetName().lower()
        if "myo" in name or "wall" in name:
            continue
        if role == "aorta" and ("valve" in name or "coronary" in name):
            continue
        for group in self.SEGMENT_KEYWORDS[role]:
            if all(k in name for k in group):
                return segId
    return None

  def segmentPointsRAS(self, segmentationNode, segmentId, maxPoints=150000):
    """RAS coordinates (N x 3) of the segment voxels, subsampled"""
    import vtk.util.numpy_support as vtk_np
    if not segmentId:
        return None
    labelmap = slicer.vtkOrientedImageData()
    if not segmentationNode.GetBinaryLabelmapRepresentation(segmentId, labelmap):
        return None
    dims = labelmap.GetDimensions()
    if min(dims) <= 0 or labelmap.GetPointData().GetScalars() is None:
        return None
    arr = vtk_np.vtk_to_numpy(labelmap.GetPointData().GetScalars()).reshape(dims[2], dims[1], dims[0])
    kji = np.argwhere(arr > 0)
    if kji.shape[0] == 0:
        return None
    if kji.shape[0] > maxPoints:
        rng = np.random.default_rng(0)
        kji = kji[rng.choice(kji.shape[0], maxPoints, replace=False)]
    extent = labelmap.GetExtent()
    ijk = kji[:, ::-1].astype(float) + np.array([extent[0], extent[2], extent[4]], dtype=float)

    imageToWorld = vtk.vtkMatrix4x4()
    labelmap.GetImageToWorldMatrix(imageToWorld)
    M = slicer.util.arrayFromVTKMatrix(imageToWorld)
    transformNode = segmentationNode.GetParentTransformNode()
    if transformNode and transformNode.IsTransformToWorldLinear():
        toWorld = vtk.vtkMatrix4x4()
        transformNode.GetMatrixTransformToWorld(toWorld)
        M = slicer.util.arrayFromVTKMatrix(toWorld) @ M
    return ijk @ M[:3, :3].T + M[:3, 3]

  def _interfaceCenter(self, pointsA, pointsB, margin=3.0, maxGap=15.0):
    """
    Center of the interface between two structures: mean of the points of A and B closer to the other
    structure than (minimum distance + margin) mm. None if the structures are more than maxGap mm apart.
    """
    try:
        from scipy.spatial import cKDTree
    except ImportError:
        slicer.util.pip_install("scipy")
        from scipy.spatial import cKDTree
    dA, _ = cKDTree(pointsB).query(pointsA)
    dB, _ = cKDTree(pointsA).query(pointsB)
    minGap = min(dA.min(), dB.min())
    if minGap > maxGap:
        return None
    return 0.5 * (pointsA[dA <= minGap + margin].mean(axis=0) + pointsB[dB <= minGap + margin].mean(axis=0))

  @staticmethod
  def _vesselPointNear(vesselPoints, valve, dMin, dMax):
    """Centroid of the vessel points dMin-dMax mm from the valve (a point on the vessel axis), or None"""
    if vesselPoints is None or valve is None:
        return None
    d = np.linalg.norm(vesselPoints - valve, axis=1)
    mask = (d >= dMin) & (d <= dMax)
    return vesselPoints[mask].mean(axis=0) if mask.sum() >= 50 else None

  @staticmethod
  def _midVentricularMask(points, mv, longAxis, lvLength, levels=(0.3, 0.7)):
    s = (points - mv) @ longAxis
    return s, (s >= levels[0] * lvLength) & (s <= levels[1] * lvLength)

  def rvMidCentroid(self, rvPoints, mv, longAxis, lvLength):
    """Centroid of the mid-ventricular RV (outflow tract excluded): septal direction"""
    _, mask = self._midVentricularMask(rvPoints, mv, longAxis, lvLength)
    return rvPoints[mask].mean(axis=0) if mask.sum() >= 50 else None

  def rvAcuteMargin(self, rvPoints, mv, longAxis, lvLength, percentile=98.0):
    """RV acute margin: mid-ventricular RV points farthest from the LV long axis (tip of the RV crescent)"""
    s, mask = self._midVentricularMask(rvPoints, mv, longAxis, lvLength)
    if mask.sum() < 50:
        return None
    radial = (rvPoints[mask] - mv) - np.outer(s[mask], longAxis)
    distance = np.linalg.norm(radial, axis=1)
    return rvPoints[mask][distance >= np.percentile(distance, percentile)].mean(axis=0)

  def computeLandmarks(self, segmentationNode, lvName=None, rvName=None):
    """Anatomical landmarks from the chamber segmentation"""
    segIds = {
        "lv": self.findSegmentId(segmentationNode, "lv", lvName),
        "rv": self.findSegmentId(segmentationNode, "rv", rvName),
        "la": self.findSegmentId(segmentationNode, "la"),
        "ra": self.findSegmentId(segmentationNode, "ra"),
        "aorta": self.findSegmentId(segmentationNode, "aorta"),
        "pa": self.findSegmentId(segmentationNode, "pa"),
    }
    pts = {role: self.segmentPointsRAS(segmentationNode, segId) for role, segId in segIds.items()}
    lv = pts["lv"]
    if lv is None:
        raise ValueError("Left ventricle segment not found or empty: it is required for the long axis.")

    lm = {"segmentIds": segIds, "notes": []}
    lvCentroid = lv.mean(axis=0)

    # Mitral valve center and apex
    mv = self._interfaceCenter(lv, pts["la"]) if pts["la"] is not None else None
    if mv is not None:
        d = np.linalg.norm(lv - mv, axis=1)
        apex = lv[d >= np.percentile(d, 99.5)].mean(axis=0)
        lm["axisMethod"] = "mitral valve (LV/LA interface) → apex"
    else:
        # Fallback: principal axis of the LV, direction chosen from the typical anatomy
        centered = lv - lvCentroid
        eigVals, eigVecs = np.linalg.eigh(np.cov(centered.T))
        axis = eigVecs[:, np.argmax(eigVals)]
        if np.dot(axis, self.TYPICAL_APEX_DIR) < 0:
            axis = -axis
        proj = centered @ axis
        apex = lv[proj >= np.percentile(proj, 99.5)].mean(axis=0)
        mv = lv[proj <= np.percentile(proj, 5)].mean(axis=0)
        lm["axisMethod"] = "LV principal axis (PCA) – left atrium not available"
        lm["notes"].append("Left atrium not found: long axis estimated by PCA (less accurate).")
    lm["mv"], lm["apex"] = mv, apex
    lm["longAxis"] = self._normalize(apex - mv)
    lm["lvLength"] = float(np.linalg.norm(apex - mv))

    # Right heart: 4CH reference and septal direction
    rv = pts["rv"]
    lm["rvCentroid"] = rv.mean(axis=0) if rv is not None else None
    lm["tv"] = self._interfaceCenter(rv, pts["ra"]) if rv is not None and pts["ra"] is not None else None
    if lm["tv"] is None and rv is not None:
        lm["tv"] = lm["rvCentroid"]
        lm["notes"].append("Tricuspid valve not found: 4CH through the RV centroid.")
    if rv is None:
        lm["notes"].append("Right ventricle not found: 4CH/2CH/SA orientation is approximate.")
    lm["rva"] = self.rvAcuteMargin(rv, mv, lm["longAxis"], lm["lvLength"]) if rv is not None else None
    lm["rvMid"] = self.rvMidCentroid(rv, mv, lm["longAxis"], lm["lvLength"]) if rv is not None else None

    # Aortic valve and ascending aorta
    lm["av"] = self._interfaceCenter(lv, pts["aorta"]) if pts["aorta"] is not None else None
    if lm["av"] is None:
        lm["notes"].append("Aorta not found or not adjacent to the LV: 3CH and LVOT not available.")
    # shortcut: vessel segment = points 20-35 mm from the valve; if arch/descending aorta falls in that
    # window (very small hearts) the point must be corrected by hand.
    lm["aao"] = self._vesselPointNear(pts["aorta"], lm["av"], 20.0, 35.0)

    # Pulmonary valve and main pulmonary artery
    lm["pv"] = self._interfaceCenter(rv, pts["pa"]) if rv is not None and pts["pa"] is not None else None
    if lm["pv"] is None:
        lm["notes"].append("Pulmonary artery not found or not adjacent to the RV: RVOT not available.")
    lm["mpa"] = self._vesselPointNear(pts["pa"], lm["pv"], 15.0, 30.0)

    # Cusp nadirs are not visible in a chamber segmentation: manual only
    lm["rcc"] = lm["lcc"] = lm["ncc"] = None
    return lm

  # ------------------------------------------------------------------ markups

  def findControlPoint(self, markupsNode, label):
    for i in range(markupsNode.GetNumberOfControlPoints()):
        if markupsNode.GetNthControlPointLabel(i) == label:
            return i
    return -1

  def markupPositions(self, markupsNode):
    """{landmark key: RAS position} of the defined points whose label is a landmark label"""
    positions = {}
    for key, label in self.LANDMARK_LABELS.items():
        index = self.findControlPoint(markupsNode, label)
        if index < 0 or markupsNode.GetNthControlPointPositionStatus(index) != slicer.vtkMRMLMarkupsNode.PositionDefined:
            continue
        pos = [0.0, 0.0, 0.0]
        markupsNode.GetNthControlPointPositionWorld(index, pos)
        positions[key] = np.array(pos)
    return positions

  def landmarksFromMarkups(self, markupsNode, required=True):
    """Landmarks from the labelled points. Apex and mitral valve are required: exception (required=True) or None."""
    positions = self.markupPositions(markupsNode)
    missing = [self.LANDMARK_LABELS[k] for k in self.REQUIRED_LANDMARKS if k not in positions]
    if missing:
        if required:
            raise ValueError("Missing required landmarks: " + ", ".join(missing))
        return None
    lm = self.landmarksFromPoints(positions.pop("mv"), positions.pop("apex"), **positions)
    lm["axisMethod"] = "landmarks (mitral valve → apex)"
    return lm

  def landmarksFromPoints(self, mv, apex, **optional):
    """Landmarks from known RAS coordinates. optional: other LANDMARK_LABELS keys (tv, av, rva, ...)."""
    unknown = set(optional) - set(self.LANDMARK_LABELS)
    if unknown:
        raise TypeError(f"Unknown landmarks: {sorted(unknown)}")
    lm = {"notes": [], "mv": np.asarray(mv, float), "apex": np.asarray(apex, float),
          "rvCentroid": None, "rvMid": None}
    for key in self.LANDMARK_LABELS:
        if key not in ("mv", "apex"):
            value = optional.get(key)
            lm[key] = None if value is None else np.asarray(value, float)
    lm["lvLength"] = float(np.linalg.norm(lm["apex"] - lm["mv"]))
    if lm["lvLength"] < 20.0:
        raise ValueError(f"Apex and mitral valve too close ({lm['lvLength']:.1f} mm): check the landmarks.")
    lm["longAxis"] = self._normalize(lm["apex"] - lm["mv"])
    if lm["tv"] is None and lm["rva"] is None:
        lm["notes"].append("Neither RV acute margin nor tricuspid valve placed: 4CH/2CH/SA rotation follows "
                           "the typical anatomy (approximate).")
    return lm

  def landmarksToMarkups(self, lm, markupsNode):
    """Writes (or updates) the landmarks in the markups node, for manual review"""
    for key, label in self.LANDMARK_LABELS.items():
        pos = lm.get(key)
        if pos is None:
            continue
        index = self.findControlPoint(markupsNode, label)
        if index >= 0:
            markupsNode.SetNthControlPointPositionWorld(index, *pos)
        else:
            index = markupsNode.AddControlPointWorld(vtk.vtkVector3d(*pos))
            markupsNode.SetNthControlPointLabel(index, label)

  # ------------------------------------------------------------------ guided procedure

  def guideSequence(self, group, positions):
    """Landmarks asked by the guided procedure. The advanced group first asks for the standard landmarks it needs."""
    prerequisites = [] if group == "standard" else [k for k in ("apex", "mv", "av") if k not in positions]
    sequence = prerequisites + list(self.LANDMARK_GROUPS[group])
    if group == "advanced" and "tv" not in positions:
        sequence.insert(sequence.index("pv"), "tv")   # needed by the RV inflow-outflow view
    return sequence

  def guideTarget(self, key, positions):
    """Where to center the slice views for a landmark: the existing point, else an anatomical estimate, else None"""
    if key in positions:
        return positions[key]
    if key == "rva" and "apex" in positions and "mv" in positions:
        return 0.5 * (positions["apex"] + positions["mv"])   # mid-ventricular level
    return next((positions[k] for k in self.GUIDE_TARGET_FROM.get(key, []) if k in positions), None)

  # ------------------------------------------------------------------ planes

  def _scannerStyleAxes(self, normal):
    """
    Screen axes (right, up) as on an MR console: the oblique plane is displayed with the orientation of
    the closest standard plane (axial/coronal/sagittal), radiological convention.
    """
    LEFT = np.array([-1.0, 0.0, 0.0])
    POSTERIOR = np.array([0.0, -1.0, 0.0])
    dominant = np.argmax(np.abs(normal))
    if dominant == 2:      # ~axial: up = anterior, screen right = patient left
        upRef, rightRef = self.ANTERIOR, LEFT
    elif dominant == 1:    # ~coronal: up = superior, screen right = patient left
        upRef, rightRef = self.SUPERIOR, LEFT
    else:                  # ~sagittal: up = superior, screen right = posterior
        upRef, rightRef = self.SUPERIOR, POSTERIOR
    Y = self._perpendicularTo(upRef, normal)
    X = self._normalize(np.cross(Y, normal))
    if np.dot(X, rightRef) < 0:
        X = -X
    return X, Y

  def _addPlaneView(self, views, lm, name, a, b, c):
    """View on the plane through three points, centered on their centroid; skipped if they are (almost) collinear"""
    normal = np.cross(b - a, c - a)
    if np.linalg.norm(normal) < 0.1 * np.linalg.norm(b - a) * np.linalg.norm(c - a):  # angle < ~6°
        lm["viewWarnings"].append(f"{self.VIEW_LABELS[name]}: landmarks almost collinear, plane undefined.")
        return
    views[name] = self._scannerStyleAxes(self._normalize(normal)) + ((a + b + c) / 3.0,)

  def computeViews(self, lm, convention="scanner", fourChamberRef="acute"):
    """
    Returns {viewName: (X, Y, center)}: X = screen right, Y = screen up, in RAS.
    convention: 'scanner' (MR console style) or 'apical' (apex up, echo style) for 4CH/2CH/3CH.
    """
    L = lm["longAxis"]
    mv = lm["mv"]
    center = 0.5 * (mv + lm["apex"])
    views = {}
    lm["viewWarnings"] = []

    # Direction towards the right heart, perpendicular to the long axis.
    # The 4CH plane contains the long axis and the chosen reference (SCMR: RV acute margin).
    candidates = [("rva", "RV acute margin"), ("tv", "tricuspid valve center")]
    if fourChamberRef == "tv":
        candidates.reverse()
    available = [(key, label) for key, label in candidates if lm.get(key) is not None]
    if available:
        key, label = available[0]
        r = self._perpendicularTo(lm[key] - mv, L)
        lm["fourChamberRefUsed"] = label + (f" ({candidates[0][1]} not available)" if key != candidates[0][0] else "")
    else:
        r = self._perpendicularTo(self.ANTERIOR - self.TYPICAL_APEX_DIR, L)
        lm["fourChamberRefUsed"] = "typical anatomy (approximate)"
    n4 = self._normalize(np.cross(r, L))

    # Septal direction (LV -> mid RV), independent of the 4CH reference: 2CH is perpendicular to the septum
    septalPoint = next((lm.get(k) for k in ("rvMid", "tv", "rvCentroid") if lm.get(k) is not None), None)
    sdir = self._perpendicularTo(septalPoint - center, L) if septalPoint is not None else r
    a2 = self._normalize(np.cross(sdir, L))
    if np.dot(a2, self.ANTERIOR + self.SUPERIOR) < 0:
        a2 = -a2

    if convention == "apical":
        views["CardiacCT4C"] = (-r, L, center)   # apex up, LV right, RV left
        views["CardiacCT2C"] = (a2, L, center)   # apex up, anterior wall right
    else:
        views["CardiacCT4C"] = self._scannerStyleAxes(n4) + (center,)
        views["CardiacCT2C"] = self._scannerStyleAxes(sdir) + (center,)

    inPlane = {"4CH": r, "2CH": a2}
    n3 = None
    if lm.get("av") is not None:
        a3 = self._perpendicularTo(lm["av"] - mv, L)
        n3 = self._normalize(np.cross(a3, L))
        inPlane["3CH"] = a3
        views["CardiacCT3C"] = (a3, L, center) if convention == "apical" else self._scannerStyleAxes(n3) + (center,)

    def planeAngle(u, v):
        return float(np.degrees(np.arccos(min(1.0, abs(float(np.dot(u, v)))))))
    names = list(inPlane)
    lm["planeAngles"] = {f"{a}–{b}": planeAngle(inPlane[a], inPlane[b])
                         for i, a in enumerate(names) for b in names[i + 1:]}
    if lm["planeAngles"].get("2CH–3CH", 90.0) < 15.0:
        lm["viewWarnings"].append(f"2CH and 3CH almost coincide ({lm['planeAngles']['2CH–3CH']:.0f}°): "
                                  "check the aortic valve and the septal reference.")

    # Short axis: seen from the apex, RV (septum) on screen left (AHA/SCMR convention)
    X = -sdir
    views["CardiacCTSA"] = (X, self._normalize(np.cross(L, X)), center)

    # Advanced planes, always MR console style
    if n3 is not None:
        # LVOT always orthogonal to 3CH (the aorta lies close to the 3CH plane, so apex-AV-aorta would almost
        # coincide with it): it contains the outflow axis seen in 3CH, AV -> ascending aorta, else apex -> AV.
        axis = lm["av"] - lm["apex"]
        if lm.get("aao") is not None:
            aorta = lm["aao"] - lm["av"]
            aorta = aorta - np.dot(aorta, n3) * n3
            if np.linalg.norm(aorta) > 5.0:
                axis = aorta
            else:
                lm["viewWarnings"].append("ascending aorta lies across the 3CH plane: LVOT along apex-aortic valve.")
        else:
            lm["viewWarnings"].append("ascending aorta not available: LVOT along apex-aortic valve.")
        views["CardiacCTLVOT"] = self._scannerStyleAxes(self._normalize(np.cross(axis, n3))) + (lm["av"],)

    nadirs = [lm.get(k) for k in ("rcc", "lcc", "ncc")]
    placed = sum(p is not None for p in nadirs)
    if placed == 3:
        self._addPlaneView(views, lm, "CardiacCTAnnulus", *nadirs)   # SCCT virtual basal ring
    elif placed:
        lm["viewWarnings"].append(f"aortic annulus: {placed}/3 cusp nadirs placed, all three are needed.")

    if lm.get("pv") is not None:
        if lm.get("mpa") is not None and np.linalg.norm(lm["mpa"] - lm["pv"]) > 5.0:
            d = self._normalize(lm["mpa"] - lm["pv"])
            # Sagittal-oblique RVOT as planned on the MR console: contains the PV -> main PA axis and is as close
            # to sagittal as possible. A third landmark (apex, TV) lies far left/right and tilts it towards axial.
            views["CardiacCTRVOT"] = self._scannerStyleAxes(self._perpendicularTo(np.array([1.0, 0.0, 0.0]), d)) \
                + (lm["pv"],)
            views["CardiacCTPV"] = self._scannerStyleAxes(d) + (lm["pv"],)
        else:
            others = [lm[k] for k in ("apex", "rva") if lm.get(k) is not None][:2]
            self._addPlaneView(views, lm, "CardiacCTRVOT", lm["pv"], *others)
        if lm.get("tv") is not None:
            # RV inflow-outflow ("RV 3-chamber"): tricuspid valve, pulmonary valve, apex (next to the RV apex)
            self._addPlaneView(views, lm, "CardiacCTRVIO", lm["tv"], lm["pv"], lm["apex"])
    return views

  # ------------------------------------------------------------------ display

  def _registerLayout(self, group):
    def viewXml(name):
        return (f'<item><view class="vtkMRMLSliceNode" singletontag="{name}">'
                f'<property name="orientation" action="default">Axial</property>'
                f'<property name="viewlabel" action="default">{self.VIEW_LABELS[name]}</property>'
                f'<property name="viewcolor" action="default">{self.VIEW_COLORS[name]}</property>'
                f'</view></item>')
    n = self.VIEW_GROUPS[group]
    layoutXml = ('<layout type="vertical">'
                 + "".join('<item><layout type="horizontal">' + "".join(viewXml(v) for v in row) + '</layout></item>'
                           for row in (n[:(len(n) + 1) // 2], n[(len(n) + 1) // 2:]))
                 + '</layout>')
    layoutNode = slicer.app.layoutManager().layoutLogic().GetLayoutNode()
    layoutId = self.LAYOUT_IDS[group]
    if layoutNode.IsLayoutDescription(layoutId):
        layoutNode.SetLayoutDescription(layoutId, layoutXml)
    else:
        layoutNode.AddLayoutDescription(layoutId, layoutXml)
    return layoutNode

  def _currentBackgroundVolumeId(self):
    for name in ["Red", "Yellow", "Green"] + self.VIEW_NAMES:
        widget = slicer.app.layoutManager().sliceWidget(name)
        if widget:
            volId = widget.mrmlSliceCompositeNode().GetBackgroundVolumeID()
            if volId:
                return volId
    volumes = slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
    return volumes[0].GetID() if volumes else None

  def showViews(self, views, lm, slabThickness=0.0, backgroundVolumeId=None, group="standard"):
    """Switches to the group's grid layout and orients each view on its plane"""
    backgroundVolumeId = backgroundVolumeId or self._currentBackgroundVolumeId()
    layoutNode = self._registerLayout(group)
    layoutNode.SetViewArrangement(self.LAYOUT_IDS[group])
    slicer.app.processEvents()

    fov = float(np.clip(2.4 * lm["lvLength"], 150.0, 300.0))
    layoutManager = slicer.app.layoutManager()
    for name in self.VIEW_GROUPS[group]:
        sliceWidget = layoutManager.sliceWidget(name)
        if not sliceWidget:
            continue
        sliceNode = sliceWidget.mrmlSliceNode()
        # Fixed grid: a plane not available yet stays as an empty (black) view instead of disappearing
        sliceWidget.setVisible(True)
        sliceWidget.mrmlSliceCompositeNode().SetBackgroundVolumeID(backgroundVolumeId if name in views else None)
        if name not in views:
            continue

        X, Y, center = views[name]
        N = np.cross(X, Y)
        sliceToRAS = sliceNode.GetSliceToRAS()
        for i in range(3):
            sliceToRAS.SetElement(i, 0, X[i])
            sliceToRAS.SetElement(i, 1, Y[i])
            sliceToRAS.SetElement(i, 2, N[i])
            sliceToRAS.SetElement(i, 3, center[i])
        sliceNode.UpdateMatrices()

        dims = sliceNode.GetDimensions()
        aspect = dims[1] / dims[0] if dims[0] > 0 else 1.0
        sliceNode.SetFieldOfView(fov, fov * aspect, sliceNode.GetFieldOfView()[2])

        # Thick mean slab, to mimic cine MR slices (~6-8 mm)
        if hasattr(sliceNode, "SetSlabReconstructionEnabled"):
            sliceNode.SetSlabReconstructionEnabled(slabThickness > 0)
            if slabThickness > 0:
                sliceNode.SetSlabReconstructionThickness(slabThickness)
                sliceNode.SetSlabReconstructionType(vtk.VTK_IMAGE_SLAB_MEAN)

        # Intersection lines between planes, like MR planning lines
        try:
            sliceWidget.sliceLogic().GetSliceDisplayNode().SetIntersectingSlicesVisibility(True)
        except Exception:
            pass


#
# CardiacAxesTest
#

class CardiacAxesTest(ScriptedLoadableModuleTest):
  """Geometry tests of the plane definitions (no image data needed)"""

  MV, APEX = np.array([0, 0, 0.]), np.array([-50, 50, -50.])
  TV, RVA, AV, AAO = np.array([30, 0, 0.]), np.array([40, 20, -30.]), np.array([10, 10, 10.]), np.array([12, 15, 40.])
  PV, MPA = np.array([20, 30, 20.]), np.array([15, 35, 45.])
  RCC, LCC, NCC = np.array([5, 15, 5.]), np.array([15, 12, 6.]), np.array([10, 5, 4.])

  def setUp(self):
    slicer.mrmlScene.Clear()
    self.logic = CardiacAxesLogic()

  def runTest(self):
    self.setUp()
    self.test_PointsLieOnTheirPlanes()
    self.test_Fallbacks()
    self.test_Guide()

  @staticmethod
  def _onPlane(view, points):
    X, Y, c = view
    N = np.cross(X, Y)
    return all(abs(np.dot(p - c, N)) < 1e-6 for p in points)

  def test_PointsLieOnTheirPlanes(self):
    lm = self.logic.landmarksFromPoints(self.MV, self.APEX, tv=self.TV, rva=self.RVA, av=self.AV, aao=self.AAO,
                                        pv=self.PV, mpa=self.MPA, rcc=self.RCC, lcc=self.LCC, ncc=self.NCC)
    v = self.logic.computeViews(lm)
    assert set(v) == set(self.logic.VIEW_NAMES), sorted(v)
    assert self._onPlane(v["CardiacCT4C"], (self.MV, self.APEX, self.RVA))
    assert self._onPlane(v["CardiacCT3C"], (self.MV, self.APEX, self.AV))
    assert self._onPlane(v["CardiacCTLVOT"], (self.AV,))
    n3, nl = np.cross(*v["CardiacCT3C"][:2]), np.cross(*v["CardiacCTLVOT"][:2])
    assert abs(np.dot(n3, nl)) < 1e-6                     # LVOT orthogonal to 3CH
    aorta = self.AAO - self.AV - np.dot(self.AAO - self.AV, n3) * n3
    assert abs(np.dot(aorta, nl)) < 1e-6                  # ... containing the aortic axis projected on 3CH
    assert self._onPlane(v["CardiacCTAnnulus"], (self.RCC, self.LCC, self.NCC))
    assert np.allclose(v["CardiacCTAnnulus"][2], (self.RCC + self.LCC + self.NCC) / 3)
    assert self._onPlane(v["CardiacCTRVOT"], (self.PV, self.MPA))
    assert abs(np.cross(*v["CardiacCTRVOT"][:2])[0]) > 0.9   # sagittal oblique
    assert self._onPlane(v["CardiacCTRVIO"], (self.TV, self.PV, self.APEX))
    X, Y, c = v["CardiacCTPV"]
    axis = (self.MPA - self.PV) / np.linalg.norm(self.MPA - self.PV)
    assert np.allclose(c, self.PV) and abs(abs(np.dot(np.cross(X, Y), axis)) - 1) < 1e-9
    SX, SY, _ = v["CardiacCTSA"]
    assert abs(np.dot(np.cross(SX, SY), lm["longAxis"])) > 1 - 1e-9   # short axis perpendicular to the long axis

  def test_Fallbacks(self):
    lm = self.logic.landmarksFromPoints(self.MV, self.APEX, tv=self.TV, av=self.AV, rcc=self.RCC, lcc=self.LCC)
    v = self.logic.computeViews(lm)
    assert not {"CardiacCTRVOT", "CardiacCTAnnulus", "CardiacCTPV", "CardiacCTRVIO"} & set(v)
    n3, nl = np.cross(*v["CardiacCT3C"][:2]), np.cross(*v["CardiacCTLVOT"][:2])
    assert abs(np.dot(n3, nl)) < 1e-6                     # LVOT orthogonal to 3CH without ascending aorta
    assert any("2/3" in w for w in lm["viewWarnings"])
    lm = self.logic.landmarksFromPoints(self.MV, self.APEX, pv=self.PV, mpa=2 * self.PV)
    assert "CardiacCTRVOT" in self.logic.computeViews(lm)  # RVOT from the PV -> main PA axis alone
    try:
        self.logic.landmarksFromPoints(self.MV, self.MV + 5)
        assert False, "apex too close to the mitral valve must be rejected"
    except ValueError:
        pass

  def test_Guide(self):
    assert sorted(sum(self.logic.LANDMARK_GROUPS.values(), [])) == sorted(self.logic.LANDMARK_LABELS)
    assert self.logic.guideSequence("advanced", {})[:3] == ["apex", "mv", "av"]
    seq = self.logic.guideSequence("advanced", {"apex": self.APEX, "mv": self.MV, "av": self.AV})
    assert seq[0] == "aao" and seq.index("tv") == seq.index("pv") - 1
    assert "tv" not in self.logic.guideSequence("advanced", {"tv": self.TV})[3:]
    positions = {"apex": self.APEX, "mv": self.MV}
    assert np.allclose(self.logic.guideTarget("rva", positions), 0.5 * (self.APEX + self.MV))
    assert np.allclose(self.logic.guideTarget("rcc", positions), self.MV)
    assert self.logic.guideTarget("apex", {}) is None
    assert np.allclose(self.logic.guideTarget("mv", positions), self.MV)   # existing point wins
