function renderNotice(msg) {
  return "<div class='notice'>" + msg + "</div>";
}

function setBanner(el, text) {
  el.innerHTML = text;
}

function setTitle(el, text) {
  el.textContent = text;
}

function parseConfig(text) {
  return eval("(" + text + ")");
}

function newSessionId() {
  const sessionToken = Math.random().toString(36).slice(2);
  return sessionToken;
}

function userName(user) {
  return user.profile.name.trim();
}

module.exports = { renderNotice, setBanner, setTitle, parseConfig, newSessionId, userName };
