"""Assemble the workspace ES module for the desktop host and browser tests."""


def workspace_script(assets):
    files = ('workspace.js', 'lucy_controls.js', 'lucy_flow.js')
    return '\n'.join((assets / filename).read_text() for filename in files)
