# scripts/record-demo.sh plays this tape in a copy of tests/sample/.
# Each Wait+Screen has expected output: the recording fails when the real output is different.
Output demo.gif

Require crap4blood
Require bloodwork

Set Shell bash
Set Width 1100
Set Height 560
Set FontSize 20
Set Padding 24
Set Theme "Catppuccin Mocha"
Set TypingSpeed 40ms
Set CursorBlink false
Set Framerate 20

Type "crap4blood --version"
Enter
Wait+Screen /crap4blood \d+\.\d+\.\d+\n/
Wait
Sleep 800ms

Type "crap4blood"
Enter
Wait+Screen /FAIL 1\/6 functions have CRAP >= 6\.00/
Wait
Type "echo $?"
Enter
Wait+Screen /echo \$\?\n1\n/
Sleep 3s
Ctrl+L

Type "crap4blood --summary"
Enter
Wait+Screen /average CRAP: 4\.50/
Wait
Sleep 2s
Ctrl+L

Type "crap4blood --top 3 --sort crap"
Enter
Wait+Screen /FAIL 1\/6 functions/
Wait
Sleep 2s
Ctrl+L

Type "crap4blood --format markdown"
Enter
Wait+Screen /\| FAIL \|/
Wait
Sleep 2500ms
Ctrl+L

Type "crap4blood --write-baseline crap-baseline.json"
Enter
Wait+Screen /tests passed/
Wait
Type "crap4blood --baseline crap-baseline.json"
Enter
Wait+Screen /PASS 0 regressions/
Wait
Type "echo $?"
Enter
Wait+Screen /echo \$\?\n0\n/
Sleep 3s
