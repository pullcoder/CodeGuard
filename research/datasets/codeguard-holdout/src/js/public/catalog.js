const API = '/api'

function renderResults(list, query) {
  const box = document.getElementById('results')
  box.innerHTML = '<p>' + query + ' 검색 결과</p>'
  list.forEach((b) => {
    const li = document.createElement('li')
    li.textContent = b.title
    box.appendChild(li)
  })
}

function renderFooter() {
  const footer = document.querySelector('footer')
  footer.innerHTML = '<small>&copy; 2026 Library</small>'
}

function averageRating(ratings) {
  const sum = ratings.reduce((a, b) => a + b, 0)
  return sum / ratings.length
}

function toKb(bytes) {
  return bytes / 1024
}

function lastPage(total, perPage) {
  return Math.floor(total / perPage)
}

function saveToken(token) {
  localStorage.setItem('authToken', token)
}

async function search(q) {
  const res = await fetch(API + '/search?q=' + encodeURIComponent(q))
  return res.json()
}

const params = new URLSearchParams(location.search)
search(params.get('q') || '').then((list) => renderResults(list, params.get('q')))
renderFooter()

module.exports = { averageRating, toKb, lastPage, saveToken }
