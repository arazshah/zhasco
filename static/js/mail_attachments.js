(() => {
    const input = document.getElementById('id_attachments');
    const zone = document.getElementById('mail-attachment-drop');
    const list = document.getElementById('mail-attachment-list');
    if (!input || !zone || !list || typeof DataTransfer === 'undefined') return;
    let files = [];
    function update() {
        const transfer = new DataTransfer();
        files.forEach(file => transfer.items.add(file));
        input.files = transfer.files;
        list.replaceChildren();
        files.forEach((file, index) => {
            const row = document.createElement('li');
            row.style.marginTop = '8px';
            const name = document.createElement('span');
            name.textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB) `;
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.textContent = 'حذف';
            remove.style.color = '#b91c1c';
            remove.setAttribute('aria-label', `حذف ${file.name}`);
            remove.addEventListener('click', () => { files.splice(index, 1); update(); });
            row.append(name, remove);
            list.append(row);
        });
    }
    input.addEventListener('change', () => { files.push(...input.files); update(); });
    zone.addEventListener('dragover', event => { event.preventDefault(); zone.style.borderColor = '#8b2890'; });
    zone.addEventListener('dragleave', () => { zone.style.borderColor = ''; });
    zone.addEventListener('drop', event => {
        event.preventDefault();
        zone.style.borderColor = '';
        files.push(...event.dataTransfer.files);
        update();
    });
})();
