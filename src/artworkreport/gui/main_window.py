"""Main window of ArtworkReport: panel lifecycle, photo viewer, zone tree,
zone properties and measurements."""

from __future__ import annotations

import pathlib
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QMainWindow,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from artworkreport.gui.photo_viewer import PhotoViewer
from artworkreport.gui.zone_panel import ZonePanel
from artworkreport.model.panel import Photo
from artworkreport.persistence import panel_repository
from artworkreport.readers.reader_factory import ReaderFactory
from artworkreport.services import file_integrity, panel_service


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.panel = None
        self.panel_dir = None
        self.factory = ReaderFactory()
        self.current_photo_id = None

        self.setWindowTitle("ArtworkReport")
        self.resize(1200, 800)

        self.viewer = PhotoViewer()
        self.viewer.zone_drawn.connect(self.on_zone_drawn)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewer)
        self.setCentralWidget(central)

        self.zone_tree = QTreeWidget()
        self.zone_tree.setHeaderLabel("Zones (groupe / sous-groupe)")
        self.zone_tree.itemClicked.connect(self.on_tree_clicked)
        left = QDockWidget("Panneau", self)
        left.setWidget(self.zone_tree)
        self.addDockWidget(Qt.LeftDockWidgetArea, left)

        self.zone_panel = ZonePanel()
        self.zone_panel.zone_updated.connect(self.on_zone_updated)
        self.zone_panel.measurement_added.connect(self.on_measurement_added)
        right = QDockWidget("Propriétés & mesures", self)
        right.setWidget(self.zone_panel)
        self.addDockWidget(Qt.RightDockWidgetArea, right)

        self._build_menus()
        self._update_title()

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu("&Fichier")
        act_new = QAction("Nouveau panneau…", self)
        act_new.triggered.connect(self.new_panel)
        file_menu.addAction(act_new)
        act_open = QAction("Ouvrir un panneau…", self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_panel)
        file_menu.addAction(act_open)
        act_save = QAction("Enregistrer le panneau", self)
        act_save.setShortcut(QKeySequence.StandardKey.Save)
        act_save.triggered.connect(self.save_panel)
        file_menu.addAction(act_save)
        file_menu.addSeparator()
        act_photo = QAction("Ajouter une photo du panneau…", self)
        act_photo.triggered.connect(self.add_photo)
        file_menu.addAction(act_photo)

        zone_menu = self.menuBar().addMenu("&Zone")
        act_poly = QAction("Nouvelle zone (polygone)…", self)
        act_poly.triggered.connect(lambda: self.start_drawing("polygon"))
        zone_menu.addAction(act_poly)
        act_point = QAction("Nouvelle zone (point)…", self)
        act_point.triggered.connect(lambda: self.start_drawing("point"))
        zone_menu.addAction(act_point)

        tools_menu = self.menuBar().addMenu("&Outils")
        act_reloc = QAction("Relocaliser les fichiers (rapport)", self)
        act_reloc.triggered.connect(self.relocate_all)
        tools_menu.addAction(act_reloc)
        act_fit = QAction("Ajuster la vue", self)
        act_fit.triggered.connect(self.viewer.fit_in_view)
        tools_menu.addAction(act_fit)

    def _update_title(self) -> None:
        name = self.panel.name if self.panel else "sans panneau"
        self.setWindowTitle(f"ArtworkReport — {name}")

    # ---------- panel lifecycle ----------

    def new_panel(self) -> None:
        name, ok = QInputDialog.getText(self, "Nouveau panneau", "Nom du panneau :")
        if not ok or not name.strip():
            return
        directory = QFileDialog.getExistingDirectory(
            self, "Dossier du projet (contiendra le .panel.json)"
        )
        if not directory:
            return
        self.panel = panel_service.create_panel(name.strip())
        self.panel_dir = pathlib.Path(directory)
        self.current_photo_id = None
        self.refresh_zone_tree()
        self.zone_panel.setup(self.panel, self.panel_dir, self.factory)
        self._update_title()
        self.statusBar().showMessage("Panneau créé — ajoutez une photo pour commencer.")
        self.add_photo()

    def open_panel(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Ouvrir un panneau", str(pathlib.Path.home()),
            "Bases de panneau ArtworkReport (*.panel.json);;Tous les fichiers (*)",
        )
        if not path:
            return
        try:
            self.panel = panel_repository.load(path)
        except Exception as error:
            QMessageBox.critical(self, "Ouverture impossible", str(error))
            return
        self.panel_dir = pathlib.Path(path).parent
        self.zone_panel.setup(self.panel, self.panel_dir, self.factory)
        self.refresh_zone_tree()
        self._update_title()
        main_photo = next(
            (p for p in self.panel.photos if p.id == self.panel.main_photo_id),
            self.panel.photos[0] if self.panel.photos else None,
        )
        self.current_photo_id = main_photo.id if main_photo else None
        if main_photo:
            self._load_photo_display(main_photo)
        self.statusBar().showMessage(
            f"Panneau « {self.panel.name} » — {len(self.panel.zones)} zones, "
            f"{len(self.panel.measurements)} mesures"
        )

    def save_panel(self) -> None:
        if self.panel is None:
            return
        if self.panel_dir is None:
            directory = QFileDialog.getExistingDirectory(self, "Dossier du projet")
            if not directory:
                return
            self.panel_dir = pathlib.Path(directory)
            self.zone_panel.setup(self.panel, self.panel_dir, self.factory)
        target = self.panel_dir / f"{self.panel.name}.panel.json"
        try:
            panel_repository.save(self.panel, target)
        except Exception as error:
            QMessageBox.critical(self, "Enregistrement impossible", str(error))
            return
        self.statusBar().showMessage(f"Panneau enregistré : {target}")
        self._update_title()

    def add_photo(self) -> None:
        if self.panel is None:
            QMessageBox.information(self, "Aucun panneau", "Créez ou ouvrez d'abord un panneau.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Photographie du panneau", str(pathlib.Path.home()),
            "Images (*.png *.jpg *.jpeg *.tif *.tiff);;Tous les fichiers (*)",
        )
        if not path:
            return
        photo = panel_service.add_photo(self.panel, path, self.panel_dir)
        if self.panel.main_photo_id is None:
            panel_service.set_main_photo(self.panel, photo.id)
        self.current_photo_id = photo.id
        self._load_photo_display(photo)
        self.statusBar().showMessage(f"Photo référencée : {photo.file.filename}")

    # ---------- photo & drawing ----------

    def _load_photo_display(self, photo: Photo) -> None:
        path, state = file_integrity.resolve_ref(
            photo.file, self.panel_dir or ".", [], self.panel.data_roots if self.panel else []
        )
        loaded = self.viewer.load_photo(path) if path is not None else False
        if loaded:
            self.viewer.display_zones(self.panel.zones, photo.id)
        else:
            self.statusBar().showMessage(
                f"Photo introuvable ({photo.file.filename}) — utilisez Outils → Relocaliser"
            )

    def start_drawing(self, shape: str) -> None:
        if self.panel is None or self.current_photo_id is None:
            QMessageBox.information(self, "Photo requise", "Ajoutez d'abord une photographie.")
            return
        self.viewer.set_drawing_mode(shape)
        self.statusBar().showMessage(
            "Cliquez pour placer les sommets ; double-clic (ou Entrée) pour terminer."
            if shape == "polygon"
            else "Cliquez pour placer le point."
        )

    def on_zone_drawn(self, shape: str, points) -> None:
        name, ok = QInputDialog.getText(self, "Nouvelle zone", "Nom de la zone :")
        if not ok or not name.strip():
            self.statusBar().showMessage("Zone annulée.")
            return
        zone = panel_service.add_zone(
            self.panel,
            name.strip(),
            shape=shape,
            coordinates={"x": [p.x() for p in points], "y": [p.y() for p in points]},
            photo_id=self.current_photo_id,
        )
        self.viewer.display_zones(self.panel.zones, self.current_photo_id)
        self.refresh_zone_tree()
        self.statusBar().showMessage(f"Zone « {zone.name} » créée ({zone.id})")

    # ---------- zone tree & properties ----------

    def refresh_zone_tree(self) -> None:
        self.zone_tree.clear()
        if self.panel is None:
            return
        groups: dict[str, dict[str, list]] = {}
        for zone in self.panel.zones:
            groups.setdefault(zone.color_group or "(sans groupe)", {}).setdefault(
                zone.color_subgroup or "", []
            ).append(zone)
        for group, subgroups in sorted(groups.items()):
            group_item = QTreeWidgetItem([group])
            self.zone_tree.addTopLevelItem(group_item)
            for subgroup, zones in sorted(subgroups.items()):
                parent = group_item
                if subgroup:
                    parent = QTreeWidgetItem([subgroup])
                    group_item.addChild(parent)
                for zone in sorted(zones, key=lambda z: z.name):
                    item = QTreeWidgetItem([zone.name])
                    item.setData(0, Qt.UserRole, zone.id)
                    parent.addChild(item)
        self.zone_tree.expandAll()

    def on_tree_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        zone_id = item.data(0, Qt.UserRole)
        if not zone_id:
            return
        zone = self.panel.zone(zone_id)
        self.zone_panel.set_zone(zone)
        self.viewer.highlight_zone(zone_id)

    def on_zone_updated(self, zone_id: str) -> None:
        self.refresh_zone_tree()
        self.viewer.display_zones(self.panel.zones, self.current_photo_id)
        self.statusBar().showMessage(f"Zone mise à jour ({zone_id}) — pensez à enregistrer.")

    def on_measurement_added(self, measurement_id: str) -> None:
        self.statusBar().showMessage(f"Mesure ajoutée ({measurement_id})")

    # ---------- tools ----------

    def relocate_all(self) -> None:
        if self.panel is None:
            return
        search = [str(self.panel_dir)] if self.panel_dir else []
        extra = QFileDialog.getExistingDirectory(
            self, "Dossier supplémentaire où chercher (optionnel)"
        )
        if extra:
            search.append(extra)
        report = file_integrity.relocation_report(self.panel, self.panel_dir or ".", search)
        self.zone_panel.refresh_measurements()
        QMessageBox.information(
            self, "Relocalisation",
            f"Résolus : {len(report['resolved'])}\n"
            f"À relocaliser : {len(report['needs_relocation'])}\n"
            f"Modifiés (SHA-256 différent) : {len(report['changed'])}",
        )
        self.statusBar().showMessage(f"Relocalisation : {report}")


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("ArtworkReport")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
