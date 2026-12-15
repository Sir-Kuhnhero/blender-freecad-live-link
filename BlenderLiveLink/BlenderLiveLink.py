import sys
import os
import json
import uuid

import socket
from PySide6 import QtCore, QtWidgets
import FreeCAD as App
import FreeCADGui as Gui
from PySide6.QtGui import QAction
from tempfile import TemporaryDirectory
import re
from subprocess import Popen
import shlex
import Mesh
import MeshPart
from dataclasses import dataclass

@dataclass
class objectClass:
    name: str = None
    label: str = None
    position:  App.Vector = None
    rotation: App.Rotation = None
    mesh: Mesh = None
    mesh_path: str = None
    material: list = None
    visible: bool = None
    document_id: str = None
    instance_id: str = None

@dataclass
class objectTreeClass:
    object: objectClass
    children: list['objectTreeClass']

    def to_dict(self):
        return {
            "object": {
                "name": self.object.name,
                "label": self.object.label,
                "position": [self.object.position.x, self.object.position.y, self.object.position.z] if self.object.position is not None else None,
                "rotation": [self.object.rotation.Q[0], self.object.rotation.Q[1], self.object.rotation.Q[2], self.object.rotation.Q[3]] if self.object.rotation is not None else None,
                "mesh": self.object.mesh.Name if self.object.mesh else None,
                "mesh_path": self.object.mesh_path,
                "material": list(self.object.material) if self.object.material is not None else None,
                "visible": self.object.visible,
                "document_id": self.object.document_id,
                "instance_id": self.object.instance_id
            },
            "children": [child.to_dict() for child in self.children]
        }


METADATA_OBJECT_NAME = "FreeCADLiveLinkMetadata"
DOCUMENT_ID_PROPERTY = "FreeCADLiveLinkDocumentId"
OBJECT_ID_PROPERTY = "FreeCADLiveLinkObjectId"
IDENTITY_GROUP = "FreeCAD Live Link"


def _get_or_create_id(obj, property_name, description):
    if not hasattr(obj, property_name):
        obj.addProperty("App::PropertyString", property_name, IDENTITY_GROUP, description)
    value = getattr(obj, property_name, None)
    if not value:
        value = str(uuid.uuid4())
        setattr(obj, property_name, value)
    return str(value)


def get_document_id(doc):
    metadata = doc.getObject(METADATA_OBJECT_NAME)
    if metadata is None:
        metadata = doc.addObject("App::FeaturePython", METADATA_OBJECT_NAME)
        metadata.Label = "FreeCAD Live Link Metadata"
        view_object = getattr(metadata, "ViewObject", None)
        if view_object is not None:
            view_object.Visibility = False
    
    return _get_or_create_id(
        metadata, DOCUMENT_ID_PROPERTY, "Persistent document identity for Blender sync"
    )


def get_object_id(obj):
    return _get_or_create_id(
        obj, OBJECT_ID_PROPERTY, "Persistent FreeCAD object identity for Blender sync"
    )


def _get_view_visibility(obj):
    '''Return the object's own FreeCAD view visibility.'''
    view_object = getattr(obj, "ViewObject", None)
    if view_object is None:
        return True
    return bool(getattr(view_object, "Visibility", True))


def _is_visible_in_freedcad(obj):
    '''Return effective visibility, including hidden ancestor groups.'''
    current = obj
    while current is not None:
        if not _get_view_visibility(current):
            return False

        get_parent_group = getattr(current, "getParentGroup", None)
        if get_parent_group is None:
            break

        try:
            parent = get_parent_group()
        except Exception:
            break

        if parent is None or parent is current:
            break
        current = parent

    return True

def _get_visible_color(target):
    view_object = getattr(target, "ViewObject", None)

    if view_object is None:
        return None

    color = getattr(view_object, "ShapeColor", None)
    if color is None:
        diffuse_colors = getattr(view_object, "DiffuseColor", None)
        if diffuse_colors:
            first_color = diffuse_colors[0] if isinstance(diffuse_colors[0], (tuple, list)) else diffuse_colors
            color = first_color

    try:
        if color is None or len(color) < 3:
            return None
        return tuple(float(component) for component in color[:3])
    except (TypeError, ValueError):
        return None

def _get_material_color(obj):
    '''Returns the RGB color of the base model. Links and parts will be traversed to find the base model. Returns None if no color is found.'''
    obj_type = getattr(obj, "TypeId", None)

    # if object is a link go to the linked object and get its color
    if obj_type == "App::Link":
        linked_object = getattr(obj, "LinkedObject", None)
        
        if linked_object is not None:
            color = _get_material_color(linked_object)

            if color is not None:
                return color

    # if object is a body, get its color
    if obj_type == "PartDesign::Body":
        return _get_visible_color(obj)

    # if the object is a part, get the color of the first body, part or link in the part
    if obj_type == "App::Part":
        for child in getattr(obj, "Group", []):
            child_type = getattr(child, "TypeId", None)
            if child_type == "PartDesign::Body" or child_type == "App::Part" or child_type == "App::Link":
                return _get_material_color(child)

    return None

def _get_material(obj):
    '''Return the object's visible RGB color, or a base grey if unavailable.'''

    color = _get_material_color(obj)
    if color is not None:
        return color
    return (1.0, 0.0, 1.0)


def print_object_tree(tree: objectTreeClass, indent=0):
    App.Console.PrintMessage(' ' * indent + f"Object Name: {tree.object.name}, Label: {tree.object.label}, Position: {tree.object.position}, Rotation: {tree.object.rotation}, Mesh: {tree.object.mesh}\n")
    for child in tree.children:
        print_object_tree(child, indent + 4)

def confirm_sync_options(method):
    dialog = QtWidgets.QDialog(Gui.getMainWindow())
    dialog.setWindowTitle(f"Blender {method.capitalize()}")
    dialog.setMinimumWidth(380)

    layout = QtWidgets.QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QtWidgets.QLabel(f"{method.capitalize()} to Blender")
    title_font = title.font()
    title_font.setPointSize(14)
    title_font.setBold(True)
    title.setFont(title_font)
    layout.addWidget(title)

    hint = QtWidgets.QLabel(
        "Choose what to send. Unchecked data is not transferred and the existing Blender objects keep their values."
    )
    hint.setWordWrap(True)
    layout.addWidget(hint)

    data_group = QtWidgets.QGroupBox("Object data")
    data_layout = QtWidgets.QGridLayout(data_group)
    data_layout.setContentsMargins(12, 10, 12, 10)
    data_layout.setSpacing(8)

    checkboxes = {}
    option_specs = (
        ("mesh", "Mesh", True, "Replace the Blender mesh with the FreeCAD geometry."),
        ("position", "Position", True, "Copy the object's position from FreeCAD."),
        ("rotation", "Rotation", True, "Copy the object's rotation from FreeCAD."),
        ("material", "Material", True, "Copy the object's visible color from FreeCAD."),
        ("visibility", "Visibility", True, "Mirror FreeCAD visibility in Blender. If unchecked, visibility is not changed."),
    )
    for index, (key, label, checked, tooltip) in enumerate(option_specs):
        checkbox = QtWidgets.QCheckBox(label)
        checkbox.setChecked(checked)
        checkbox.setToolTip(tooltip)
        data_layout.addWidget(checkbox, index // 2, index % 2)
        checkboxes[key] = checkbox
    layout.addWidget(data_group)

    advanced_toggle = QtWidgets.QToolButton()
    advanced_toggle.setText("Advanced options")
    advanced_toggle.setCheckable(True)
    advanced_toggle.setChecked(False)
    advanced_toggle.setAutoRaise(True)
    advanced_toggle.setArrowType(QtCore.Qt.ArrowType.RightArrow)
    advanced_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    layout.addWidget(advanced_toggle)

    advanced_container = QtWidgets.QWidget()
    advanced_layout = QtWidgets.QVBoxLayout(advanced_container)
    advanced_layout.setContentsMargins(0, 0, 0, 0)
    advanced_layout.setSpacing(6)

    # add advanced options here
    # advanced_layout.addWidget()

    advanced_container.setVisible(False)
    
    layout.addWidget(advanced_container)

    def set_advanced_visible(checked):
        advanced_container.setVisible(checked)
        advanced_toggle.setArrowType(
            QtCore.Qt.ArrowType.DownArrow if checked else QtCore.Qt.ArrowType.RightArrow
        )

    advanced_toggle.toggled.connect(set_advanced_visible)

    buttons = QtWidgets.QDialogButtonBox(
        QtWidgets.QDialogButtonBox.StandardButton.Ok
        | QtWidgets.QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText(
        method.capitalize()
    )
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
        return None
    return {name: checkbox.isChecked() for name, checkbox in checkboxes.items()}

def sync_or_export_to_blender(method):
    """Export objects to Blender as new bodies (using only label as name)"""
    selection = []
    doc = None
    confirmed = False
    try:
        doc = App.activeDocument()
        if not doc:
            raise RuntimeError("No active document to export")

        selection = Gui.Selection.getSelectionEx()
        objects_to_export = [x.Object for x in selection] or [doc.ActiveObject]

        if not objects_to_export:
            raise RuntimeError("No objects selected to export")

        options = confirm_sync_options(method)
        if not options:
            return
        confirmed = True

        objectTrees = create_objectTree(doc, objects_to_export, options)

        if not objectTrees:
            raise RuntimeError("No objects to export")

        print_object_tree(objectTrees[0])

        if objectTrees:
            temp_dir = TemporaryDirectory()
            os.makedirs(temp_dir.name, exist_ok=True)
            objectTrees = export_meshes(doc, temp_dir, objectTrees)

            # create message as JSON
            message_data = {
                "method": method,
                "path": "Soon to be deprecated",
                "options": options,
                "objects": [tree.to_dict() for tree in objectTrees]
            }
            message = json.dumps(message_data)
           
            try:
                status_message = send_message_to_blender(message)
                if not status_message.startswith("Successfully"):
                    QtWidgets.QMessageBox.warning(
                        Gui.getMainWindow(),
                        "Blender sync failed",
                        status_message,
                    )
            except ConnectionRefusedError:
                QtWidgets.QMessageBox.warning(
                    Gui.getMainWindow(),
                    "Blender is unavailable",
                    "Could not connect to Blender at localhost:25000. Make sure Blender "
                    "is running and the FreeCAD Live Link add-on is enabled, then try again.",
                )
            finally:
                temp_dir.cleanup()
        else:
            raise RuntimeError("No objects to export")

    finally:
        if confirmed:
            App.closeDocument('meshes_to_export')
            for x in selection:
                Gui.Selection.addSelection(doc.Name, x.ObjectName)

def create_objectTree(doc, objects_to_export, options, parent_instance_path=None, parent_visible=True) -> list[objectTreeClass]:
    # Create temporary document to store meshes
    tmp_doc = App.newDocument('meshes_to_export', temp=True)

    objectTrees = []
    document_id = get_document_id(doc)
    root_call = parent_instance_path is None
    parent_instance_path = parent_instance_path or []

    angular_deflection = 0.07  # Default angular deflection

    for body in objects_to_export:
        if body is None or body.Name == METADATA_OBJECT_NAME or body.TypeId not in (
            'Mesh::Feature',
            'PartDesign::Body',
            'App::Part',
            'App::Link',
            'Assembly::AssemblyObject',
            'Assembly::AssemblyLink',
        ):
            continue

        obj = objectClass()
        children = []
        instance_path = parent_instance_path + [get_object_id(body)]

        # universal properties
        obj.name = body.Name
        obj.label = body.Label
        obj.document_id = document_id
        obj.instance_id = "/".join(instance_path)
        if options["material"]:
            obj.material = _get_material(body)
        if options["position"]:
            obj.position = body.Placement.Base
        if options["rotation"]:
            obj.rotation = body.Placement.Rotation
        if options["visibility"]:
            obj.visible = (
                _is_visible_in_freedcad(body)
                if root_call
                else parent_visible and _get_view_visibility(body)
            )
        child_parent_visible = obj.visible if obj.visible is not None else True

        if body.TypeId == 'Mesh::Feature':
            if options["mesh"]:
                obj.mesh = body
        elif body.TypeId == 'PartDesign::Body':
            if options["mesh"]:
                # Create mesh at origin by using shape without placement
                shape_copy = body.Shape.copy()
                shape_copy.Placement = App.Placement()

                mesh = tmp_doc.addObject('Mesh::Feature', f'{doc.Name}_{body.Name}')
                mesh.Mesh = MeshPart.meshFromShape(
                    shape_copy, LinearDeflection=0.1, AngularDeflection=angular_deflection, Relative=False
                )
                obj.mesh = mesh
        elif body.TypeId == 'App::Link':
            if options["mesh"]:
                # Create mesh at origin by using shape without placement
                shape_copy = body.Shape.copy()
                shape_copy.Placement = App.Placement()

                mesh = tmp_doc.addObject('Mesh::Feature', f'{doc.Name}_{body.Name}')
                mesh.Mesh = MeshPart.meshFromShape(
                    shape_copy, LinearDeflection=0.1, AngularDeflection=angular_deflection, Relative=False
                )
                obj.mesh = mesh
        elif body.TypeId == 'Assembly::AssemblyObject':
            children = create_objectTree(
                doc, body.Group, options,
                parent_instance_path=instance_path,
                parent_visible=child_parent_visible,
            )
        elif body.TypeId == 'App::Part':
            children = create_objectTree(
                doc, body.Group, options,
                parent_instance_path=instance_path,
                parent_visible=child_parent_visible,
            )
        elif body.TypeId == 'Assembly::AssemblyLink':
            children = create_objectTree(
                doc, [body.LinkedObject], options,
                parent_instance_path=instance_path,
                parent_visible=child_parent_visible,
            )

        objectTrees.append(objectTreeClass(object=obj, children=children))

    return objectTrees

def export_meshes(doc, temp_dir, objectTrees):
    new_trees: list[objectTreeClass] = []

    for tree in objectTrees:
        if tree.object.mesh:
            object_path = os.path.join(temp_dir.name, f"{tree.object.name}.obj")
            Mesh.export([tree.object.mesh], object_path)
            
            tree.object.mesh_path = object_path
        if tree.children:
            tree.children = export_meshes(doc, temp_dir, tree.children)
        new_trees.append(tree)
    
    return new_trees

def send_message_to_blender(message):
    """Send a message to Blender via socket and return the response"""
    server_address = ('localhost', 25000)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client_socket:
        client_socket.connect(server_address)
        client_socket.sendall(message.encode())
        status_message = client_socket.recv(1024).decode()
    return status_message

def create_menu():
    main_menu = Gui.getMainWindow().menuBar()
    if any(
        action.menu() and action.menu().title() == "Blender"
        for action in main_menu.actions()
    ):
        return False

    menu = QtWidgets.QMenu("Blender")

    actionExport = QAction("Export to Blender", menu)
    actionExport.triggered.connect(lambda: sync_or_export_to_blender("export"))
    menu.addAction(actionExport)

    actionSync = QAction("Sync to Blender", menu)
    actionSync.triggered.connect(lambda: sync_or_export_to_blender("sync"))
    menu.addAction(actionSync)

    help_action = next(
        (action for action in main_menu.actions() if action.text().replace("&", "") == "Help"),
        None,
    )
    if help_action:
        main_menu.insertMenu(help_action, menu)
    else:
        main_menu.addMenu(menu)
    return True