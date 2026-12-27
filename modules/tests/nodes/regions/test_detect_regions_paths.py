"""Detect regions: what it gives and sends on a stand-in YOLO session, and the folders it may read its model from."""
from __future__ import annotations

import importlib
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from modules.nodes.regions import detect_regions as node_module
from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.path_roots import open_root
from modules.tests.run_node import run_node
from modules.utils.allowed_path import PathOutsideRoots
from modules.utils.helpers.detection import load_label_map, yolo


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "outside" / "detector.onnx"
    path.parent.mkdir()
    path.write_bytes(b"onnx")
    path.with_suffix(".txt").write_text("person\ncar\n", encoding="utf-8")
    return path


def test_the_node_refuses_a_model_outside_the_roots(model, monkeypatch):
    monkeypatch.setattr(node_module, "load_yolo_session", lambda **_: pytest.fail("an outside model reached ONNX"))
    with pytest.raises(PathOutsideRoots, match=r"^model_path: .*lf_nodes_roots"):
        run_node(node_module.LF_DetectRegions, image=torch.zeros(1, 8, 8, 3), model_path=str(model))


def test_the_session_loader_and_the_label_sidecar_refuse_an_outside_model(model, monkeypatch):
    monkeypatch.setattr(yolo, "_ensure_ort", lambda: None)
    with pytest.raises(PathOutsideRoots, match=r"^model_path: "):
        yolo.load_yolo_session(model_path=model)
    with pytest.raises(PathOutsideRoots, match=r"^model_path's label sidecar: "):
        load_label_map(model)


def test_the_label_sidecar_of_a_model_inside_a_root_is_read(model, monkeypatch):
    open_root(monkeypatch, model.parent)
    assert load_label_map(model) == ["person", "car"]


def test_a_detector_listed_by_the_onnx_selector_may_be_read(monkeypatch, tmp_path):
    import folder_paths

    from modules.utils.allowed_path import allowed_path

    monkeypatch.setattr(folder_paths, "models_dir", str(tmp_path / "models"), raising=False)
    onnx_root = tmp_path / "models" / "onnx"  # where ONNX_ROOT sits: a folder ComfyUI registers no key for
    assert allowed_path(onnx_root / "yolo" / "detector.onnx", what="model_path").is_relative_to(onnx_root.resolve())


class _Yolo:
    """Two boxes on a 64x64 canvas, whatever the picture: a small sure one and a large less sure one."""

    def get_providers(self):
        return ['CPUExecutionProvider']

    def get_inputs(self):
        return [SimpleNamespace(name='images', shape=[1, 3, 64, 64])]

    def get_outputs(self):
        return [SimpleNamespace(name='predictions')]

    def run(self, _names, _feeds):
        rows = np.zeros((1, 10, 7), np.float32)  # x, y, width, height, objectness, two class scores
        rows[0, 0] = [16, 16, 16, 8, 1, 0.75, 0]
        rows[0, 1] = [40, 40, 24, 24, 1, 0, 0.5]
        return [rows]


@pytest.fixture
def overlays(monkeypatch):
    """The pictures saved for the compare widget, unwritten: the n-th is at ``preview-n``."""
    saved = []

    def save(picture):
        saved.append(picture)
        return SimpleNamespace(url=f'preview-{len(saved)}')

    monkeypatch.setattr(importlib.import_module('modules.utils.helpers.detection.append_compare_entry'),
                        'cache_generated_preview', save)
    return saved


@pytest.fixture
def detector(model, monkeypatch):
    loaded = []
    open_root(monkeypatch, model.parent)
    monkeypatch.setattr(node_module, 'load_yolo_session', lambda **asked: loaded.append(asked) or _Yolo())
    return model.resolve(), loaded


def _compared(index, first):
    return {'cells': {'lfImage': {'shape': 'image', 'lfValue': f'preview-{first}', 'value': ''},
                      'lfImage_after': {'shape': 'image', 'lfValue': f'preview-{first + 1}', 'value': ''}},
            'id': f'image_{index + 1}', 'value': f'Comparison {index + 1}'}


def _region(image, order, box, confidence, class_id, label, **more):
    x0, y0, x1, y1 = box
    width, height = float(x1 - x0), float(y1 - y0)
    return {
        'id': f'region_{image}_{order}', 'index': order, 'bbox': box, 'bbox_float': [float(one) for one in box],
        'bbox_xywh': [(x0 + x1) / 2, (y0 + y1) / 2, width, height], 'width': width, 'height': height,
        'area': width * height, 'confidence': confidence, 'confidence_object': 1.0, 'confidence_class': confidence,
        'class_id': class_id, 'label': label, 'detector_id': f'region_{order}', 'image_index': image, **more,
    }


def _detector_info(model_path, label, **runtime):
    return {
        'model_label': label, 'model_path': str(model_path), 'model_name': 'detector.onnx',
        'providers': ['CPUExecutionProvider'], 'input_shape': None, 'input_size': None, 'class_labels': None,
        'class_labels_source': None, 'mask_coefficient_count': None, 'mask_prototype_shape': None,
        'label_override_source': None, **runtime,
    }


def test_gives_and_sends_every_word_from_the_lists_a_graph_hands_it(detector, overlays, heard):
    model_path, loaded = detector
    images = torch.zeros(2, 64, 64, 3)
    earlier = {'id': 'kept from the widget'}
    given = run_node(
        node_module.LF_DetectRegions, image=[images], model_path=[str(model_path)], model_label=['Pets'],
        confidence_threshold=[0.4], iou_threshold=[0.5], max_regions=[700], class_filter=['cat; dog'],
        class_labels=['cat,dog'], preferred_label=[' Dog '], selection_strategy=['AREA'], select_index=[0],
        ui_widget=[{'nodes': [earlier]}], node_id='9',
    )
    settings = {
        'confidence_threshold': 0.4, 'iou_threshold': 0.5, 'max_regions': 512, 'class_filter': ['cat', 'dog'],
        'class_filter_raw': 'cat; dog', 'class_labels_override': ['cat', 'dog'], 'preferred_label': 'Dog',
        'selection_strategy': 'area', 'select_index': 0,
    }
    detected = _detector_info(
        model_path, 'Pets', input_shape={'height': 64, 'width': 64}, input_size=64, class_labels=['cat', 'dog'],
        class_labels_source='override', mask_coefficient_count=0, label_override_source='manual')
    metas = []
    for image in range(2):
        cat = _region(image, 0, [8, 12, 24, 20], 0.75, 0, 'cat', is_selected=False)
        dog = _region(image, 1, [28, 28, 52, 52], 0.5, 1, 'dog', selection_reason='preferred_label', is_selected=True)
        metas.append({'image_index': image, 'image_height': 64, 'image_width': 64, 'regions': [cat, dog],
                      'selected_region': dog, 'selected_index': 1, 'detector': detected, 'settings': settings,
                      'count': 2})
    payload = {'dataset': {'nodes': [earlier, _compared(0, 1), _compared(1, 3)]}}
    assert given == {'ui': {'lf_output': [payload]}, 'result': (metas[0], metas)}
    assert given['result'][0] is given['result'][1][0]
    assert heard == [('lf-detectregions', {**payload, 'node': '9'})]
    assert loaded == [{'model_path': model_path}]
    assert len(overlays) == 4 and torch.equal(overlays[0], images[:1]) and overlays[1].shape == (1, 64, 64, 3)
    assert float(overlays[1].sum()) > 0


def test_left_alone_it_takes_the_sidecar_labels_and_the_surest_region(detector, overlays, heard):
    model_path, _ = detector
    given = run_node(node_module.LF_DetectRegions, image=torch.zeros(1, 64, 64, 3), model_path=str(model_path),
                     node_id='9')
    meta, metas = given['result']
    person = _region(0, 0, [8, 12, 24, 20], 0.75, 0, 'person', selection_reason='confidence', is_selected=True)
    car = _region(0, 1, [28, 28, 52, 52], 0.5, 1, 'car', is_selected=False)
    assert meta == {
        'image_index': 0, 'image_height': 64, 'image_width': 64, 'regions': [person, car], 'selected_region': person,
        'selected_index': 0, 'count': 2,
        'detector': _detector_info(
            model_path, 'detector.onnx', input_shape={'height': 64, 'width': 64}, input_size=64,
            class_labels=['person', 'car'], class_labels_source='override', mask_coefficient_count=0,
            label_override_source='sidecar'),
        'settings': {
            'confidence_threshold': 0.25, 'iou_threshold': 0.45, 'max_regions': 5, 'class_filter': None,
            'class_filter_raw': None, 'class_labels_override': None, 'preferred_label': '',
            'selection_strategy': 'confidence', 'select_index': -1,
        },
    }
    assert metas == [meta]
    payload = {'dataset': {'nodes': [_compared(0, 1)]}}
    assert given['ui'] == {'lf_output': [payload]}
    assert heard == [('lf-detectregions', {**payload, 'node': '9'})]


def test_no_picture_gives_an_empty_region_document_and_no_list(detector, overlays, heard):
    model_path, _ = detector
    given = run_node(node_module.LF_DetectRegions, image=[], model_path=[str(model_path)], max_regions=[0],
                     selection_strategy=['nearest'], node_id='9')
    assert given == {'ui': {'lf_output': [{'dataset': {'nodes': []}}]}, 'result': ({
        'image_index': 0, 'image_height': None, 'image_width': None, 'regions': [], 'selected_region': None,
        'selected_index': None, 'count': 0,
        'detector': _detector_info(model_path, 'detector.onnx', label_override_source='sidecar'),
        'settings': {
            'confidence_threshold': 0.25, 'iou_threshold': 0.45, 'max_regions': 1, 'class_filter': None,
            'class_filter_raw': None, 'class_labels_override': None, 'preferred_label': '',
            'selection_strategy': 'confidence', 'select_index': -1,
        },
    }, [])}
    assert heard == [('lf-detectregions', {'dataset': {'nodes': []}, 'node': '9'})]
    assert overlays == []


@pytest.mark.parametrize('path,error,message', [
    ('', ValueError, 'Provide a YOLO ONNX model path'),
    ('missing.onnx', FileNotFoundError, 'YOLO detector model not found'),
])
def test_a_model_it_cannot_open_is_named_and_nothing_is_sent(heard, path, error, message):
    with pytest.raises(error, match=message):
        run_node(node_module.LF_DetectRegions, image=torch.zeros(1, 8, 8, 3), model_path=path)
    assert heard == []
