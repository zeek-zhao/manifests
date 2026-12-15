#!/usr/bin/env python3
"""demo_filter.py — 按组过滤 default-test.xml（build-test.sh 打包进测试镜像的构建期辅助）。"""
import sys, xml.etree.ElementTree as ET
t = ET.parse('/tmp/default-test.xml'); g = sys.argv[1]
for p in list(t.getroot().findall('project')):
    if g not in (p.get('groups') or '').split(','):
        t.getroot().remove(p)
t.write(sys.stdout, encoding='unicode')
