# Spider Solitaire

Open [spider.html](spider.html) in a browser to play offline. No installation or server is needed.

The ten-second beach intro plays when you open the game. Choose **Skip intro** or press **Esc** to play immediately. Turning off Animations in Settings or enabling reduced motion on your device skips it automatically.

## Features

- One, two, or four suits with random, daily, or numbered deals
- Optional "Deal only solvable games" setting that checks up to 10 random deals in any suit mode and warns if the search ends without a proof
- Hints, undo, redo, and game record export
- Angled walnut table with gold trim and optional ray-traced lighting
- Custom card backs, table colors, sounds, and animations
- JavaScript solver that backtracks with undo when a line dead-ends, with automatic finishing and step-by-step guidance
- Optional deep search of up to 1,000,000 positions

## How to play

1. Drag a card or a descending same-suit run onto a card one rank higher or into an empty column.
2. Fill empty columns before clicking **Deal**. Clear eight same-suit runs from King to Ace to win.
3. Press **S** to start or stop the solver. It uses Undo to try alternatives, including taking back a stock deal. It leaves moves made before you pressed **S** intact.
4. If the solver gets stuck, try a deeper search from the current position or the original deal. Both searches have limits, so they can miss a win.

## Solver checks

Run `node solver.test.cjs` with Node.js 18 or newer. To watch a tested win, choose numbered deal **7** with one or two suits, or **841** with four suits, then press **S**.
