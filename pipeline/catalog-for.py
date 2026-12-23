#!/usr/bin/env python3
"""Ülkenin girdisinin bulunduğu katalog dosyası: hazırlanan ülke regions-next.json, diğerleri regions.json.

Yayındaki uygulamalar yalnızca regions.json'u okur. Kapalı ülkenin paketleri oraya yazılmaz: 0.7.32 ve öncesi rotadaki
eksik bölge önerisinde ülkenin kapalı olduğuna bakmıyor (missingAlong). Açmak: open-country.py.
"""
import json
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
path = os.path.join(ROOT, "regions-next.json")
pending = os.path.exists(path) and any(c["id"] == sys.argv[1] for c in json.load(open(path))["countries"])
print(path if pending else os.path.join(ROOT, "regions.json"))
