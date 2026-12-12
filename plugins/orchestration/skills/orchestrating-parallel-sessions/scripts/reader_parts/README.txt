
Each <name>.py here is a block of lines moved out of render_orchdoc_reader.py unchanged: css.py
(LIGHT_VARS, DARK_VARS, CSS), done.py (the /done page's DONE_CSS, FETCH_WITHIN_JS, DONE_JS) and
js.py (the page's JavaScript strings, from PERF_WORKER_SRC to BOOT_PLATE_JS, LANDING_CSS
included). A part is not importable on its own, because the names it uses are defined in
render_orchdoc_reader.py.
