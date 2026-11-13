import { parseAmount, pkr, toPaisa } from './money';

test('formats PKR with grouping and drops .00', () => {
  expect(pkr('12000.00')).toBe('PKR 12,000');
  expect(pkr('249.5')).toBe('PKR 249.50');
  expect(pkr('-450')).toBe('-PKR 450');
  expect(pkr('1500', { sign: '+' })).toBe('+PKR 1,500');
  expect(pkr('0')).toBe('PKR 0');
});

test('paisa conversion is exact', () => {
  expect(toPaisa('249.50')).toBe(24950);
  expect(toPaisa('-0.05')).toBe(-5);
  expect(toPaisa('0.1')).toBe(10);
});

test('parses what people type', () => {
  expect(parseAmount('3,500')).toBe('3500');
  expect(parseAmount('PKR 3500.5')).toBe('3500.5');
  expect(parseAmount('0')).toBeNull();
  expect(parseAmount('12.345')).toBeNull();
  expect(parseAmount('abc')).toBeNull();
});
