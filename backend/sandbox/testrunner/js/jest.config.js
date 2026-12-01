// 생성된 Jest 테스트 실행 설정. 테스트는 /job/tests, 분석 대상 코드는 /job/src (둘 다 읽기 전용)
const path = require('path')

module.exports = {
  rootDir: '/job',
  // src 도 roots 에 있어야 커버리지 계측 대상이 된다. 테스트로 실행하는 것은 /job/tests 뿐
  roots: ['<rootDir>/tests', '<rootDir>/src'],
  testRegex: '^/job/tests/[^/]+\\.test\\.[cm]?[jt]sx?$',
  testEnvironment: 'node',
  // 테스트는 '@src/경로' 로 대상 코드를 가져온다
  moduleNameMapper: { '^@src/(.*)$': '<rootDir>/src/$1' },
  moduleFileExtensions: ['js', 'mjs', 'cjs', 'jsx', 'ts', 'tsx', 'json'],
  transform: { '\\.[cm]?[jt]sx?$': [require.resolve('babel-jest'), { configFile: path.join(__dirname, 'babel.config.js') }] },
  transformIgnorePatterns: ['/node_modules/'],
  // 설치되지 않은 패키지는 가짜 모듈로 대체 (네트워크가 없어 의존성을 설치하지 않는다)
  resolver: path.join(__dirname, 'resolver.js'),
  cacheDirectory: '/tmp/cg/jest-cache',
  watchman: false,
  haste: { retainAllFiles: false },
  modulePathIgnorePatterns: ['<rootDir>/src/node_modules'],
  // babel 계측은 별도 babel 설정과 함께 쓰면 계측되지 않아 V8 내장 커버리지를 쓴다 (줄 단위)
  coverageProvider: 'v8',
  coverageDirectory: '/tmp/cg/js-coverage',
  coverageReporters: ['json'],
  coveragePathIgnorePatterns: ['/node_modules/', '<rootDir>/tests/', '/opt/'],
  testTimeout: 10000,
}
