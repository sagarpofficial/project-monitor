// static/js/progress.js
document.addEventListener('DOMContentLoaded', function(){
  const form = document.getElementById('progressForm');
  if (!form) return;

  const addBtn = form.querySelector('button');
  const timeline = document.querySelector('.right-col');

  const pathParts = window.location.pathname.split('/');
  const projId = pathParts[pathParts.length - 1];

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    addBtn.disabled = true;
    addBtn.textContent = 'Adding...';

    const fd = new FormData(form);

    try {
      const res = await fetch(/project/${projId}/progress/add, { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok || !data.success) {
        alert(data.error || 'Could not add milestone');
        return;
      }

      const p = data.progress;
      // Prepend new timeline card (simple)
      const container = document.querySelector('.right-col');
      if (container) {
        const div = document.createElement('div');
        div.className = 'timeline-item card';
        div.innerHTML = `<div style="display:flex;justify-content:space-between">
                           <div>
                             <div style="font-weight:600">${escapeHtml(p.milestone)}</div>
                             <div style="font-size:0.85rem;color:#666;margin-top:6px;">${capitalize(p.status)} • ${p.updated_on}</div>
                           </div>
                           <div>
                             <form action="/progress/${p.id}/delete" method="post">
                               <button class="btn" style="background:#ef4444;padding:6px 8px;">Delete</button>
                             </form>
                           </div>
                         </div>
                         ${ p.note ? <div style="margin-top:8px;">${escapeHtml(p.note)}</div> : '' }`;
        container.prepend(div);
        // update progress bar by reloading page (quick) or you could call an endpoint to get new stats
        window.location.reload();
      }
    } catch (err) {
      console.error(err);
      alert('Network error');
    } finally {
      addBtn.disabled = false;
      addBtn.textContent = 'Add';
      form.reset();
    }
  });

  function capitalize(s){ return s && (s[0].toUpperCase() + s.slice(1)); }
  function escapeHtml(str){ if(!str) return ''; return String(str).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":"&#39;"}[m])); }
});