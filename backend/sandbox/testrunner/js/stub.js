// 설치되지 않은 패키지 대신 쓰는 가짜 모듈. 어떤 속성·호출이든 받아들이는 jest.fn 기반 객체
function make(name) {
  const fn = jest.fn()
  return new Proxy(fn, {
    get(target, prop) {
      if (prop === '__esModule') return true
      if (prop === 'then') return undefined
      if (prop in target) return target[prop]
      target[prop] = make(`${name}.${String(prop)}`)
      return target[prop]
    },
  })
}
module.exports = make('stub')
