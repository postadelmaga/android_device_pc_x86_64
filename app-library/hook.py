"""Inserts PcAppLibrary's three hooks at the start of the launcher's methods, in a baksmali tree (argv[1])."""
import sys, re
root = sys.argv[1] + '/com/android/launcher3/allapps/'
L = 'Lcom/android/launcher3/allapps/'
HOOKS = [
    ('AlphabeticalAppsList.smali', '.method public final addAppsWithSections(Ljava/util/List;I)I', f"""
    invoke-static {{p0, p1, p2}}, {L}PcAppLibrary;->addApps({L}AlphabeticalAppsList;Ljava/util/List;I)I
    move-result v0
    if-ltz v0, :pc_app_library_skip
    return v0
    :pc_app_library_skip
"""),
    ('BaseAllAppsAdapter.smali', f'.method public onCreateViewHolder(Landroid/view/ViewGroup;I){L}BaseAllAppsAdapter$ViewHolder;', f"""
    invoke-static {{p0, p1, p2}}, {L}PcAppLibrary;->createHolder({L}BaseAllAppsAdapter;Landroid/view/ViewGroup;I){L}BaseAllAppsAdapter$ViewHolder;
    move-result-object v0
    if-eqz v0, :pc_app_library_skip
    return-object v0
    :pc_app_library_skip
"""),
    ('BaseAllAppsAdapter.smali', f'.method public onBindViewHolder({L}BaseAllAppsAdapter$ViewHolder;I)V', f"""
    invoke-static {{p0, p1, p2}}, {L}PcAppLibrary;->bindHolder({L}BaseAllAppsAdapter;{L}BaseAllAppsAdapter$ViewHolder;I)Z
    move-result v0
    if-eqz v0, :pc_app_library_skip
    return-void
    :pc_app_library_skip
"""),
]
for name, head, code in HOOKS:
    path = root + name
    s = open(path).read()
    assert s.count(head + '\n') == 1, (name, head)
    i = s.index(head + '\n') + len(head) + 1
    m = re.match(r'    \.registers (\d+)\n', s[i:])
    assert m and int(m.group(1)) >= 4, (name, head)
    j = i + m.end()
    assert 'pc_app_library_skip' not in s[j:j + 400], 'already hooked: ' + head
    s = s[:j] + code + s[j:]
    open(path, 'w').write(s)
    print('hooked', head.split('(')[0].split()[-1])
