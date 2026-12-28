# On Windows apps
Everything above holds, with these differences. The mouse is not used and no picture is taken.

`goto` opens an app in a new window, and later steps work in it:

    {"goto": "notepad:note.txt"}      a text file (.txt, .md, .csv) in the shared folder; made if it isn't there
    {"goto": "explorer:reports"}      a folder inside the shared folder; "explorer:" is that folder itself
    {"goto": "settings:about"}        a page of Settings, to look only

The same address again goes back to that window. Notepad and Settings must not be open already: that
window is the person's. Nothing outside the shared folder is shown or changed.

Targets: role, name, text, id, class, "focused": true. There is no "css". Roles are button, textbox,
listitem, list, tab, text and so on; `see` shows them. Names are in the language of the system, so
prefer role, id and keys. Fields F: {"role": "text", "nth": 2, "get": "text"} with get one of text, name,
value, raw, checked, role, id, ref, texts, values, count, exists.

Keys, with {"press": "..."}: arrows, home, end, pageup, pagedown, tab, escape everywhere, and
- Notepad: ctrl+s, enter, backspace, delete. The menus are not used.
- File Explorer: ctrl+shift+n (new folder), f2 (rename), enter, f5, delete.
- Settings: none.

    [{"goto": "notepad:note.txt"}, {"fill": {"role": "textbox"}, "text": "Xin chào"}, {"press": "ctrl+s"},
     {"goto": "explorer:"}, {"press": "ctrl+shift+n"},
     {"fill": {"role": "textbox", "focused": true}, "text": "Tháng 1"}, {"press": "enter"},
     {"expect": {"visible": {"role": "listitem", "name": "Tháng 1", "exact": true}}}]

To rename, click the item, press f2, fill the focused textbox and press enter. "count": 2 on a click
opens a folder. Files are never opened from File Explorer.
Deleting (also to the Recycle Bin), saving over a text that this session did not write, and any button
of a dialog other than Cancel are asked about every time ("always"), and need "then". After saving over a file this one becomes true: {"page_lacks": "*note"}.

More reasons a run stops with:
not_allowed        this version doesn't do that in this app. "why" says what to use instead.
not_ours           the window shows another file or folder than the one you opened, or belongs to the person.
person_busy        the person is using mouse or keyboard. Ask them to let go, then run the rest.
window             the window is gone, didn't open, or didn't answer.
A list that "shows N% of its rows" has more: press pagedown to see the rest.
