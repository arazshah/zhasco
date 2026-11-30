const editor = document.getElementById('portal_editor');

if (editor) {
    const hideEmbeddedNavigation = () => {
        const page = editor.contentDocument;
        if (!page || !page.body) return;
        const sidebar = page.getElementById('nav-sidebar');
        if (sidebar) {
            const wrapper = sidebar.closest('#page > div');
            if (wrapper) wrapper.style.display = 'none';
        }
        const header = page.getElementById('header-inner');
        if (header && header.parentElement && header.parentElement.parentElement) {
            header.parentElement.parentElement.style.display = 'none';
        }
    };
    editor.addEventListener('load', hideEmbeddedNavigation);
    hideEmbeddedNavigation();
}
