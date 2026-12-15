import csv
import sys
from unicodedata import name
import numpy as np
from PySide6 import QtWidgets as qw
from PySide6 import QtCore
import pyqtgraph as pg
from qudi.util.widgets.scientific_spinbox import ScienDSpinBox
from qudi.gui import gui_classes as gc

import os
from pyqtgraph.exporters import ImageExporter, SVGExporter

class GridApp(qw.QWidget):
    
    sig_grid_updated = QtCore.Signal(list,list)

    def __init__(self,parent):
        super().__init__()
        self.setWindowTitle("Grid Generator")
        self.parent=parent
        #self.scanning_data_logic = self.parent._connectors['scanning_data_logic']
        #for name, connector in self.parent._connectors.items():
        #    setattr(self, name, connector)
        

        # Layout
        layout = qw.QHBoxLayout(self)

        # Plot
        self.plot = pg.PlotWidget()
        layout.addWidget(self.plot)

        self.img = pg.ImageItem()
        self.plot.addItem(self.img)

        self.scatter = pg.ScatterPlotItem(pen=None, brush='r', size=5)
        self.scatter_select = pg.ScatterPlotItem(pen=None, brush=(173, 216, 230), size=5)
        self.scatter_done = pg.ScatterPlotItem(pen=None, brush='g', size=5)
        self.scatter_current = pg.ScatterPlotItem(pen=None, brush='y', size=5)
        self.scatter_highlight = pg.ScatterPlotItem(pen=pg.mkPen('orange', width=2), brush=None, size=14, symbol='o')
        self.plot.addItem(self.scatter)
        self.plot.addItem(self.scatter_select)
        self.plot.addItem(self.scatter_done)
        self.plot.addItem(self.scatter_current)
        self.plot.addItem(self.scatter_highlight)
        self._select_data = np.full((3,2),np.nan)

        # Crosshair
        self.vLine = pg.InfiniteLine(angle=90, movable=False)
        self.hLine = pg.InfiniteLine(angle=0, movable=False)
        self.plot.addItem(self.vLine, ignoreBounds=True)
        self.plot.addItem(self.hLine, ignoreBounds=True)

        self.proxy = pg.SignalProxy(self.plot.scene().sigMouseMoved, rateLimit=60, slot=self.mouse_moved)
        self.plot.scene().sigMouseClicked.connect(self.mouse_clicked)

        self.pick_mode = None

        # Selection / manual-add state
        self.select_mode = False
        self.add_manual_mode = False
        self.selected_indices = set()
        self._drag_rect_item = None

        # Hijack the viewbox drag event so a left-drag can rubber-band select points
        self.vb = self.plot.plotItem.vb
        self._default_drag_event = self.vb.mouseDragEvent
        self.vb.mouseDragEvent = self._vb_mouse_drag_event


        scaleLayout = qw.QVBoxLayout()
        layout.addLayout(scaleLayout)
        scaleLayout.addWidget(qw.QLabel("Max value"))
        self.max_spinbox = ScienDSpinBox()
        scaleLayout.addWidget(self.max_spinbox)
        self.maxP_spinbox = ScienDSpinBox()
        self.maxP_spinbox.setSuffix('%')
        scaleLayout.addWidget(self.maxP_spinbox)
        scaleLayout.addStretch()
        scaleLayout.addWidget(qw.QLabel("Min value"))
        self.min_spinbox = ScienDSpinBox()
        scaleLayout.addWidget(self.min_spinbox)
        self.minP_spinbox = ScienDSpinBox()
        self.minP_spinbox.setSuffix('%')
        scaleLayout.addWidget(self.minP_spinbox)

        self.max_spinbox.valueChanged.connect(self.update_scale)
        self.min_spinbox.valueChanged.connect(self.update_scale)
        self.maxP_spinbox.valueChanged.connect(self.update_scaleP)
        self.minP_spinbox.valueChanged.connect(self.update_scaleP)

        

        
        inputLayout = qw.QGridLayout()
        # Corner inputs
        self.corners = [[ScienDSpinBox(), ScienDSpinBox()],
                        [ScienDSpinBox(), ScienDSpinBox()],
                        [ScienDSpinBox(), ScienDSpinBox()]]

        for ii, cornerI in enumerate(self.corners):
            inputLayout.addWidget(qw.QLabel(f'Corner {ii+1}'),ii,0)
            for jj, cornerIJ in enumerate(cornerI):
                cornerIJ.setDecimals(4)
                cornerIJ.setMinimumWidth(100)
                cornerIJ.setValue(np.random.rand()*1e-5)
                inputLayout.addWidget(cornerIJ,ii,jj+1)



        # Point counts
        self.n12 = qw.QSpinBox()
        self.n12.setMaximum(10000)
        self.n12.setValue(10)
        self.n23 = qw.QSpinBox()
        self.n23.setMaximum(10000)
        self.n23.setValue(10)

        inputLayout.addWidget(qw.QLabel("N points (1→2)"),3,0)
        inputLayout.addWidget(self.n12,3,1)
        inputLayout.addWidget(qw.QLabel("N points (2→3)"),4,0)
        inputLayout.addWidget(self.n23,4,1)
        
        layout.addLayout(inputLayout)

        # Buttons
        
        self.btn_c1 = gc.QPushButton("Pick Corner 1")
        self.btn_c2 = gc.QPushButton("Pick Corner 2")
        self.btn_c3 = gc.QPushButton("Pick Corner 3")
        self._corner_buttons = (self.btn_c1, self.btn_c2, self.btn_c3)
        for button in self._corner_buttons:
            button.setCheckable(True)

        inputLayout.addWidget(self.btn_c1,0,3)
        inputLayout.addWidget(self.btn_c2,1,3)
        inputLayout.addWidget(self.btn_c3,2,3)
        
        self.btn_make_grid = gc.QPushButton("Make grid")
        inputLayout.addWidget(self.btn_make_grid,5,0)
        self.btn_clear = gc.QPushButton("Clear grid")
        inputLayout.addWidget(self.btn_clear,5,1)
        self.btn_clear_prog = gc.QPushButton("Clear progress")
        inputLayout.addWidget(self.btn_clear_prog,5,2)

        self.btn_load_points = gc.QPushButton("Load points")
        self.btn_save_points = gc.QPushButton("Save points")
        inputLayout.addWidget(self.btn_load_points,6,0)
        inputLayout.addWidget(self.btn_save_points,6,1)

        self.btn_select = gc.QPushButton("Select Points")
        self.btn_select.setCheckable(True)
        self.btn_delete_selected = gc.QPushButton("Delete Selected")
        self.btn_add_manual = gc.QPushButton("Add Manual")
        self.btn_add_manual.setCheckable(True)

        inputLayout.addWidget(self.btn_select,7,0)
        inputLayout.addWidget(self.btn_delete_selected,7,1)
        inputLayout.addWidget(self.btn_add_manual,8,0)
        self.btn_undo_manual = gc.QPushButton("Undo")
        inputLayout.addWidget(self.btn_undo_manual,8,1)
        self._mode_buttons = (*self._corner_buttons, self.btn_select, self.btn_add_manual)

        # Connections
        self.btn_make_grid.clicked.connect(self.make_grid)
        for corner, button in enumerate(self._corner_buttons, 1):
            button.toggled.connect(lambda checked, corner=corner: self.set_pick_mode(corner, checked))
        self.btn_select.toggled.connect(self.toggle_select_mode)
        self.btn_delete_selected.clicked.connect(self.delete_selected)
        self.btn_add_manual.toggled.connect(self.toggle_add_manual_mode)
        self.btn_undo_manual.clicked.connect(self.undo_manual_point)
        self.btn_clear.clicked.connect(self.clear_grid)
        self.btn_clear_prog.clicked.connect(lambda: self.update_done(None,None))
        self.btn_load_points.clicked.connect(self.load_points_prompt)
        self.btn_save_points.clicked.connect(self.save_points_prompt)

        #Defaults
        self.grid=None
        self.gridCR=None
        self._manual_points = []

    def showEvent(self, event):
        super().showEvent(event)
        qw.QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):
        qw.QApplication.instance().removeEventFilter(self)
        self._clear_modes()
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if watched is self and event.type() == QtCore.QEvent.Type.WindowDeactivate:
            self._clear_modes()
        elif (event.type() == QtCore.QEvent.Type.MouseButtonRelease and
              isinstance(watched, qw.QWidget)):
            widget = qw.QApplication.widgetAt(event.globalPosition().toPoint())
            if widget is None:
                widget = watched
            if widget is self.plot or self.plot.isAncestorOf(widget):
                return False
            if widget in self._mode_buttons:
                return False
            keep_manual = widget is self.btn_undo_manual
            active = tuple(button for button in self._mode_buttons
                           if button.isChecked() and
                           not (keep_manual and button is self.btn_add_manual))
            if active:
                # Defer until the clicked control has processed the release.
                QtCore.QTimer.singleShot(0, lambda: self._clear_modes(active))
        return super().eventFilter(watched, event)

    def _clear_modes(self, buttons=None):
        for button in self._mode_buttons if buttons is None else buttons:
            button.setChecked(False)

    def _connect_scan_logic(self,logic):
        setattr(self,'scanning_data_logic',logic)
        
    def exec(self):
        self.load_data()
        self.update_image()
        self.show()

    def load_data(self):
        self.data = self.scanning_data_logic().get_last_history_entry(('x','y'))[0]._data[0]
        self.extent = self.scanning_data_logic().get_last_history_entry(('x','y'))[0].settings.range
        self.max_spinbox.setValue(np.max(self.data))
        self.min_spinbox.setValue(np.min(self.data))

    def update_image(self):
        (xmin, xmax), (ymin, ymax) = self.extent
        self.img.setImage(self.data)
        self.img.setRect(QtCore.QRectF(xmin, ymin, xmax - xmin, ymax - ymin))

    def update_scale(self):
        self.max_spinbox.blockSignals(True)
        self.min_spinbox.blockSignals(True)
        self.maxP_spinbox.blockSignals(True)
        self.minP_spinbox.blockSignals(True)

        maxV = float(self.max_spinbox.value())
        minV = float(self.min_spinbox.value())
        data_max = np.max(self.data)
        data_min = np.min(self.data)
        
        if maxV<minV: #Keep in correct order
            self.max_spinbox.setValue(minV)
        if minV>maxV:
            self.min_spinbox.setValue(maxV)
        
        minP = 100*(minV-data_min)/(data_max-data_min)
        maxP = 100*(maxV-data_min)/(data_max-data_min)
        self.minP_spinbox.setValue(minP)
        self.maxP_spinbox.setValue(maxP)
        self.img.setLevels([minV,maxV])

        self.max_spinbox.blockSignals(False)
        self.min_spinbox.blockSignals(False)
        self.maxP_spinbox.blockSignals(False)
        self.minP_spinbox.blockSignals(False)

    def update_scaleP(self):
        self.max_spinbox.blockSignals(True)
        self.min_spinbox.blockSignals(True)
        self.maxP_spinbox.blockSignals(True)
        self.minP_spinbox.blockSignals(True)

        maxP = float(self.maxP_spinbox.value())
        minP = float(self.minP_spinbox.value())
        data_max = np.max(self.data)
        data_min = np.min(self.data)

        if maxP<minP: #Keep in correct order
            self.max_spinbox.setValue(minP)
        if minP>maxP:
            self.min_spinbox.setValue(maxP)
        
        minV = data_min + (data_max-data_min)*minP/100
        maxV = data_min + (data_max-data_min)*maxP/100
        self.min_spinbox.setValue(minV)
        self.max_spinbox.setValue(maxV)
        self.img.setLevels([minV,maxV])

        self.max_spinbox.blockSignals(False)
        self.min_spinbox.blockSignals(False)
        self.maxP_spinbox.blockSignals(False)
        self.minP_spinbox.blockSignals(False)

    def set_pick_mode(self, corner, checked):
        if checked:
            self._clear_modes(button for button in self._mode_buttons
                              if button is not self._corner_buttons[corner-1])
            self.pick_mode = corner
        elif self.pick_mode == corner:
            self.pick_mode = None

    def mouse_moved(self, evt):
        pos = evt[0]
        if self.plot.sceneBoundingRect().contains(pos):
            mouse_point = self.plot.plotItem.vb.mapSceneToView(pos)
            self.vLine.setPos(mouse_point.x())
            self.hLine.setPos(mouse_point.y())

    def mouse_clicked(self, evt):
        pos = evt.scenePos()
        mouse_point = self.plot.plotItem.vb.mapSceneToView(pos)
        x, y = mouse_point.x(), mouse_point.y()

        if self.pick_mode is not None:
            self.corners[self.pick_mode-1][0].setValue(x)
            self.corners[self.pick_mode-1][1].setValue(y)

            self._select_data[self.pick_mode-1] = (x,y)
            self.update_done()
            self.scatter_select.setData(*self._select_data.T)

            self._corner_buttons[self.pick_mode-1].setChecked(False)
            return

        if self.add_manual_mode:
            self.add_manual_point(x, y)
            return

        if self.select_mode:
            self.toggle_nearest_point_selection(x, y)
            return

    def toggle_select_mode(self, checked):
        self.select_mode = checked
        if checked:
            self._clear_modes(button for button in self._mode_buttons
                              if button is not self.btn_select)
        else:
            self.selected_indices = set()
            self.update_selection_highlight()

    def toggle_add_manual_mode(self, checked):
        self.add_manual_mode = checked
        if checked:
            self._clear_modes(button for button in self._mode_buttons
                              if button is not self.btn_add_manual)
            self.selected_indices = set()
            self.update_selection_highlight()

    def add_manual_point(self, x, y):
        point = np.array([[x, y]])
        if self.grid is None or len(self.grid) == 0:
            self.grid = point
            self.gridCR = []
            self._manual_points = []
        else:
            self.grid = np.vstack([self.grid, point])
        self.gridCR.append(f'M{len(self.grid)-1}')
        self._manual_points.append(True)
        self.scatter.setData(self.grid[:, 0], self.grid[:, 1])
        self.sig_grid_updated.emit([list(gI) for gI in self.grid], self.gridCR)

    def undo_manual_point(self):
        if self.grid is None or not self._manual_points:
            return
        manual_indices = [i for i, is_manual in enumerate(self._manual_points) if is_manual]
        if not manual_indices:
            return
        idx = manual_indices[-1]
        keep = [i for i in range(len(self.grid)) if i != idx]
        self.grid = self.grid[keep]
        self.gridCR = [self.gridCR[i] for i in keep]
        self._manual_points = [self._manual_points[i] for i in keep]
        self.selected_indices = {
            selected_idx - (selected_idx > idx)
            for selected_idx in self.selected_indices
            if selected_idx != idx
        }
        if len(self.grid):
            self.scatter.setData(self.grid[:, 0], self.grid[:, 1])
        else:
            self.scatter.setData([])
        self.update_selection_highlight()
        self.sig_grid_updated.emit([list(gI) for gI in self.grid], self.gridCR)

    def toggle_nearest_point_selection(self, x, y):
        if self.grid is None or len(self.grid) == 0:
            return
        xspan = float(np.ptp(self.grid[:, 0])) or 1.0
        yspan = float(np.ptp(self.grid[:, 1])) or 1.0
        threshold = 0.03 * max(xspan, yspan)
        dists = np.hypot(self.grid[:, 0] - x, self.grid[:, 1] - y)
        idx = int(np.argmin(dists))
        if dists[idx] > threshold:
            return
        if idx in self.selected_indices:
            self.selected_indices.discard(idx)
        else:
            self.selected_indices.add(idx)
        self.update_selection_highlight()

    def select_points_in_rect(self, p1, p2):
        if self.grid is None or len(self.grid) == 0:
            return
        xmin, xmax = sorted((p1.x(), p2.x()))
        ymin, ymax = sorted((p1.y(), p2.y()))
        inside = np.where(
            (self.grid[:, 0] >= xmin) & (self.grid[:, 0] <= xmax) &
            (self.grid[:, 1] >= ymin) & (self.grid[:, 1] <= ymax)
        )[0]
        self.selected_indices = set(inside.tolist())
        self.update_selection_highlight()

    def update_selection_highlight(self):
        if self.grid is None or not self.selected_indices:
            self.scatter_highlight.setData([])
            return
        idx = sorted(self.selected_indices)
        pts = self.grid[idx]
        self.scatter_highlight.setData(pts[:, 0], pts[:, 1])

    def clear_grid(self):
        self.grid=None
        self._manual_points = []
        self.update_grid()

    def load_points_prompt(self):
        path, _ = qw.QFileDialog.getOpenFileName(self, "Load points", filter="CSV files (*.csv)")
        if path:
            try:
                self.load_points(path)
            except (OSError, UnicodeError, csv.Error, ValueError) as error:
                qw.QMessageBox.warning(self, "Load points", str(error))

    def save_points_prompt(self):
        path, _ = qw.QFileDialog.getSaveFileName(self, "Save points", filter="CSV files (*.csv)")
        if path:
            if not os.path.splitext(path)[1]:
                path += '.csv'
            try:
                self.save_points(path)
            except (OSError, UnicodeError, csv.Error, ValueError) as error:
                qw.QMessageBox.warning(self, "Save points", str(error))

    def save_points(self, filepath):
        """Save points, labels, and manual-point flags to a CSV file."""
        if self.grid is None or len(self.grid) == 0:
            raise ValueError("There are no points to save.")
        with open(filepath, 'w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(('x', 'y', 'label', 'manual'))
            for point, label, manual in zip(self.grid, self.gridCR, self._manual_points):
                writer.writerow((point[0], point[1], label, int(manual)))

    def load_points(self, filepath):
        """Replace the grid from a CSV with x and y columns and optional label and manual columns.

        The manual column, when present, must contain 0 or 1. Errors are raised
        without changing the existing grid.
        """
        points, labels, manual_points = [], [], []
        with open(filepath, newline='', encoding='utf-8-sig') as file:
            reader = csv.DictReader(file, strict=True)
            fields = reader.fieldnames
            if (not fields or len(fields) != len(set(fields)) or
                    not {'x', 'y'}.issubset(fields) or
                    set(fields) - {'x', 'y', 'label', 'manual'}):
                raise ValueError("CSV must have x and y columns, with optional label and manual columns.")
            for row in reader:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"Invalid columns on CSV line {reader.line_num}.")
                try:
                    point = (float(row['x']), float(row['y']))
                except ValueError as error:
                    raise ValueError(f"Invalid coordinates on CSV line {reader.line_num}.") from error
                if not np.isfinite(point).all():
                    raise ValueError(f"Coordinates must be finite on CSV line {reader.line_num}.")
                manual = row.get('manual', '0')
                if manual not in ('0', '1'):
                    raise ValueError(f"Manual flag must be 0 or 1 on CSV line {reader.line_num}.")
                points.append(point)
                labels.append(row.get('label', f'P{len(points)-1}'))
                manual_points.append(manual == '1')

        if not points:
            raise ValueError("CSV contains no points.")
        self.grid = np.array(points, dtype=float).reshape(-1, 2)
        self.gridCR = labels
        self._manual_points = manual_points
        self.selected_indices = set()
        self.update_selection_highlight()
        self.update_done()
        self.scatter_select.setData([])
        self.scatter.setData(self.grid[:, 0], self.grid[:, 1])
        self.sig_grid_updated.emit([list(point) for point in self.grid], self.gridCR)

    def delete_selected(self):
        if self.grid is None or not self.selected_indices:
            return
        keep = [i for i in range(len(self.grid)) if i not in self.selected_indices]
        self.grid = self.grid[keep]
        self.gridCR = [self.gridCR[i] for i in keep]
        self._manual_points = [self._manual_points[i] for i in keep]
        self.selected_indices = set()
        if len(self.grid):
            self.scatter.setData(self.grid[:, 0], self.grid[:, 1])
        else:
            self.scatter.setData([])
        self.update_selection_highlight()
        self.sig_grid_updated.emit([list(gI) for gI in self.grid], self.gridCR)

    def _vb_mouse_drag_event(self, ev, axis=None):
        if not self.select_mode or ev.button() != QtCore.Qt.MouseButton.LeftButton:
            self._default_drag_event(ev, axis=axis)
            return

        ev.accept()
        start = self.vb.mapSceneToView(ev.buttonDownScenePos())
        cur = self.vb.mapSceneToView(ev.scenePos())

        if ev.isStart():
            self._drag_rect_item = qw.QGraphicsRectItem()
            self._drag_rect_item.setPen(pg.mkPen('y', width=1))
            self.plot.addItem(self._drag_rect_item)

        if self._drag_rect_item is not None:
            rect = QtCore.QRectF(
                QtCore.QPointF(min(start.x(), cur.x()), min(start.y(), cur.y())),
                QtCore.QPointF(max(start.x(), cur.x()), max(start.y(), cur.y())),
            )
            self._drag_rect_item.setRect(rect)

        if ev.isFinish():
            self.select_points_in_rect(start, cur)
            if self._drag_rect_item is not None:
                self.plot.removeItem(self._drag_rect_item)
                self._drag_rect_item = None
    
    
    def make_grid(self):
        try:
            c1 = np.array([(self.corners[0][0].value()), (self.corners[0][1].value())])
            c2 = np.array([(self.corners[1][0].value()), (self.corners[1][1].value())])
            c3 = np.array([(self.corners[2][0].value()), (self.corners[2][1].value())])

            n12 = int(self.n12.value())
            n23 = int(self.n23.value())

            # Basis vectors
            v12 = c2 - c1
            v23 = c3 - c2
            # Generate grid
            grid = []
            self.gridCR = []
            for i in range(n12):
                for j in range(n23):
                    p = c1 + (i / (n12 - 1)) * v12 + (j / (n23 - 1)) * v23
                    grid.append(p)
                    self.gridCR.append(f'C{i}R{j}')

            self.grid = np.array(grid)
            self._manual_points = [False] * len(self.grid)
            self.selected_indices = set()
            self.update_selection_highlight()
            self.update_done()
            self.scatter.setData(self.grid[:, 0], self.grid[:, 1])
            self.scatter_select.setData([])
            self.sig_grid_updated.emit([list(gI) for gI in self.grid], self.gridCR)

        except Exception as e:
            print("Error:", e)

    def update_grid(self,data=None):
        if data is None:
            self.scatter.setData([])
        else:
            self.scatter.setData(*np.array(data).T)
        self.update_done()  #Reset progress

    @QtCore.Slot()
    def update_done(self,data=None,currentPoint=None):
        if data is not None:
            self.scatter_done.setData(*np.array(data).T)
        else:
            self.scatter_done.setData([])
        if currentPoint is not None:
            self.scatter_current.setData([currentPoint[0]],[currentPoint[1]])
        else:
            self.scatter_current.setData([])


    def save_plot(self, filepath):
        """ Save the current plot (image + grid points) to a file.

        The format is chosen from the file extension (e.g. .png, .jpg, .svg).
        The plot is auto-ranged and the crosshair lines are hidden during export.
        """
        filepath = str(filepath)
        ext = os.path.splitext(filepath)[1].lower()
        if not ext:
            filepath += '.png'
            ext = '.png'

        # Don't include the mouse crosshair in the saved file
        self.vLine.hide()
        self.hLine.hide()
        try:
            self.vb.autoRange()
            if ext == '.svg':
                exporter = SVGExporter(self.plot.plotItem)
            else:
                exporter = ImageExporter(self.plot.plotItem)
                exporter.parameters()['width'] = 1600  # output width in pixels
            exporter.export(filepath)
        finally:
            self.vLine.show()
            self.hLine.show()
        return filepath