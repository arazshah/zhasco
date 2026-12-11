(() => {
  function setup() {
    document.querySelectorAll('[data-news-editor]').forEach((wrapper) => {
      if (wrapper.dataset.ready) return;
      wrapper.dataset.ready = 'true';
      const editor = wrapper.querySelector('trix-editor');
      const input = wrapper.querySelector('[data-news-file]');
      const button = wrapper.querySelector('[data-news-image]');
      const status = wrapper.querySelector('[data-news-status]');
      const form = wrapper.closest('form');
      let pending = 0;
      let selection = [0, 0];
      const validFile = (file) => ['image/jpeg', 'image/png', 'image/webp'].includes(file.type) && file.size <= 5 * 1024 * 1024;
      editor.addEventListener('trix-selection-change', () => { selection = editor.editor.getSelectedRange(); });
      button.addEventListener('click', () => input.click());
      input.addEventListener('change', () => {
        const file = input.files[0];
        if (file) {
          if (!validFile(file)) {
            status.textContent = 'تصویر JPG، PNG یا WebP تا ۵ مگابایت انتخاب کنید.';
          } else {
            editor.editor.setSelectedRange(selection);
            editor.editor.insertFile(file);
          }
        }
        input.value = '';
      });
      editor.addEventListener('trix-file-accept', (event) => {
        if (!validFile(event.file)) {
          event.preventDefault();
          status.textContent = 'تصویر JPG، PNG یا WebP تا ۵ مگابایت انتخاب کنید.';
        }
      });
      editor.addEventListener('trix-attachment-add', async (event) => {
        const attachment = event.attachment;
        if (!attachment.file) return;
        pending += 1;
        button.disabled = true;
        status.textContent = 'در حال بارگذاری تصویر…';
        try {
          const data = new FormData();
          data.append('image', attachment.file);
          const response = await fetch(wrapper.dataset.uploadUrl, {
            method: 'POST', credentials: 'same-origin', body: data,
            headers: { 'X-CSRFToken': form.querySelector('[name=csrfmiddlewaretoken]').value },
          });
          if (!response.ok) throw new Error('upload');
          const result = await response.json();
          attachment.setAttributes({ url: result.url, href: result.url });
          status.textContent = 'تصویر درج شد.';
        } catch (_error) {
          attachment.remove();
          status.textContent = 'بارگذاری تصویر انجام نشد. دوباره تلاش کنید.';
        } finally {
          pending -= 1;
          button.disabled = pending > 0;
        }
      });
      form.addEventListener('submit', (event) => {
        if (pending) {
          event.preventDefault();
          status.textContent = 'لطفاً تا پایان بارگذاری تصویر صبر کنید.';
        }
      });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup);
  else setup();
})();
