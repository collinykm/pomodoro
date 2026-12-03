#!/usr/bin/env python3
"""Parse-only syntax check for Swift files, for environments without a Swift toolchain.

    pip install tree-sitter tree-sitter-swift
    python3 scripts/swift_syntax_check.py $(find LockIn -name '*.swift')

Reports ERROR / missing nodes from the tree-sitter Swift grammar. It catches unbalanced braces,
broken string interpolation and malformed declarations. It does NOT type-check, so a clean run
does not mean the project compiles: Xcode is the only real check.
"""
import sys

import tree_sitter
import tree_sitter_swift

parser = tree_sitter.Parser(tree_sitter.Language(tree_sitter_swift.language()))
bad = 0
for path in sys.argv[1:]:
    src = open(path, "rb").read()
    errors = []

    def walk(node):
        if node.type == "ERROR" or node.is_missing:
            errors.append(node)
            return
        for child in node.children:
            walk(child)

    walk(parser.parse(src).root_node)
    if errors:
        bad += 1
        print(f"== {path}: {len(errors)} error nodes")
        lines = src.splitlines()
        for e in errors[:5]:
            row = e.start_point[0]
            print(f"   line {row + 1}: {e.type} missing={e.is_missing} :: {lines[row].decode(errors='ignore').strip()[:100]}")
    else:
        print(f"ok {path}")
sys.exit(1 if bad else 0)
