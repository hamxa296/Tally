import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AskCards, RichText } from './AskRich';

test('replies get bold and bullets, and markup stays text', () => {
  const { container } = render(<RichText text={'You spent **PKR 1,030** yesterday:\n- Imtiaz 900\n- Chai 130\n<img src=x onerror=alert(1)>'} />);
  expect(screen.getByText('PKR 1,030').tagName).toBe('B');
  expect(container.querySelectorAll('li')).toHaveLength(2);
  expect(container.querySelector('img')).toBeNull();
  expect(screen.getByText('<img src=x onerror=alert(1)>')).toBeInTheDocument();
});

test('a bars card links to its screen and sizes bars to the biggest row', () => {
  const { container } = render(<MemoryRouter><AskCards cards={[{ kind: 'bars', title: 'Pots', value: null, note: null, link: '/pots',
    rows: [{ label: 'Savings', amount: 'PKR 20,000', value: 20000, tag: 'protected' }, { label: 'Mess', amount: 'PKR 5,000', value: 5000, tag: null }] }]} /></MemoryRouter>);
  expect(container.querySelector('a')?.getAttribute('href')).toBe('/pots');
  const bars = [...container.querySelectorAll<HTMLElement>('.ask-bar i')].map((b) => b.style.width);
  expect(bars).toEqual(['100%', '25%']);
});

test('single stars around a word render as italics, but a lone star stays', () => {
  render(<RichText text={'always getting *change* and never committed, 2 * 3 = 6'} />);
  expect(screen.getByText('change').tagName).toBe('EM');
  expect(screen.getByText(/2 \* 3 = 6/)).toBeInTheDocument();
});
