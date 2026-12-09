(() => {
  const form = document.querySelector('#document-upload');
  if (!form) return;
  const employer = form.querySelector('#id_employer');
  const project = form.querySelector('#id_project');
  const status = document.querySelector('#project-status');
  let controller;
  employer.addEventListener('change', async () => {
    controller?.abort();
    controller = new AbortController();
    project.replaceChildren(new Option('ابتدا کارفرما را انتخاب کنید', ''));
    project.disabled = true;
    status.textContent = '';
    if (!employer.value) return;
    status.textContent = 'در حال دریافت پروژه‌ها…';
    try {
      const url = new URL(form.dataset.projectsUrl, window.location.origin);
      url.searchParams.set('employer', employer.value);
      const response = await fetch(url, {signal: controller.signal, headers: {'Accept': 'application/json'}});
      if (!response.ok) throw new Error('projects');
      const data = await response.json();
      project.replaceChildren(new Option('پروژه را انتخاب کنید', ''));
      data.projects.forEach(item => project.add(new Option(item.title, item.id)));
      project.disabled = !data.projects.length;
      status.textContent = data.projects.length ? '' : 'این کارفرما پروژه در حال اجرا ندارد.';
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = 'دریافت پروژه‌ها انجام نشد. کارفرما را دوباره انتخاب کنید.';
    }
  });
  form.addEventListener('submit', () => {
    const button = form.querySelector('button[type=submit]');
    button.disabled = true;
    button.textContent = 'در حال ثبت سند…';
  });
})();
