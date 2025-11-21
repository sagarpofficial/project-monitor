// static/js/darkmode.js
(function(){
  const theme = localStorage.getItem('theme') || 'light';
  setTheme(theme);

  function setTheme(t){
    document.documentElement.setAttribute('data-theme', t);
    localStorage.setItem('theme', t);
  }

  window.toggleTheme = function(){
    const t = (localStorage.getItem('theme') === 'dark') ? 'light' : 'dark';
    setTheme(t);
  };
})();