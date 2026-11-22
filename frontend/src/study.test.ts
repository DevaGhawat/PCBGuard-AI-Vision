import {expect, it} from "vitest";
import {activeSlice} from "./study";

it("caps an idle interval at one minute after the last interaction", () => {
  expect(activeSlice(58010, 80000, 10)).toEqual({elapsed: 2000, idle: true});
  expect(activeSlice(80000, 81000, 10).elapsed).toBe(0);
});
it("consecutive active intervals count fractional milliseconds once", () => {
  const first = activeSlice(0.3, 1.7, 0);
  const next = activeSlice(1.7, 2.6, 0);
  expect(first.idle).toBe(false);
  expect(first.elapsed + next.elapsed).toBe(3);
});
