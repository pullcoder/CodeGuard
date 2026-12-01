// 프로젝트 코드·테스트가 가져오는 패키지를 찾지 못하면 가짜 모듈(stub.js)로 대체하고 이름을 기록한다.
// 상대 경로(프로젝트 파일)와 Jest 자체가 찾는 모듈은 대체하지 않는다.
const fs = require('fs')
const path = require('path')

const STUB = path.join(__dirname, 'stub.js')

module.exports = (request, options) => {
  try {
    return options.defaultResolver(request, options)
  } catch (e) {
    const fromJob = (options.basedir || '').startsWith('/job/')
    if (!fromJob || request.startsWith('.') || request.startsWith('/') || request.startsWith('@src/')) throw e
    try {
      fs.appendFileSync('/tmp/cg/js-stubs.txt', request + '\n')
    } catch (_) {}
    return STUB
  }
}
