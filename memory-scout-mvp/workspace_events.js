// Trusted application UI only. Never interpolate imported text into this script.
// Delegate to the native Streamlit popover instead of rendering a second menu or
// changing React-owned nodes. Keyboard/ellipsis access remains available.
if (!window.memoryScoutContextMenu) {
  window.memoryScoutContextMenu = true;
  document.addEventListener('click', function (event) {
    if (event.target.closest('.st-key-new_extraction button, .st-key-explorer_new_extraction button')) {
      const editor = document.querySelector('.st-key-document_workspace');
      if (editor) editor.scrollTop = 0;
    }
  }, true);
  document.addEventListener('contextmenu', function (event) {
    const node = event.target.closest('[class*="st-key-tree_node_"]');
    if (!node) return;
    const menu = node.querySelector('[data-testid="stPopover"] button');
    if (!menu) return;
    event.preventDefault();
    menu.click();
  });
}
