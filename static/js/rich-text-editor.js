document.addEventListener('trix-file-accept', (event) => {
  if (event.target.closest('[data-rich-text-editor]')) {
    event.preventDefault();
  }
});
