import FreeCADGui as Gui
from PySide6.QtCore import QTimer

print("Loading Blender Live Link addon...")


def create_menu():
    import BlenderLiveLink

    if BlenderLiveLink.create_menu():
        print("Blender Live Link menu added.")


def workbench_activated(name, schedule=QTimer.singleShot, add_menu=create_menu):
    schedule(0, add_menu)


Gui.getMainWindow().workbenchActivated.connect(workbench_activated)
QTimer.singleShot(0, create_menu)