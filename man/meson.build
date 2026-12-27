rst2man_prog = find_program(['rst2man', 'rst2man.py'], required: true)

man_pages = [
  {'input': 'virt-manager.rst', 'output': get_option('app-command') + '.1'},
]
if get_option('install-cli')
  man_pages += [
    {'input': 'virt-install.rst', 'output': 'virt-install.1'},
    {'input': 'virt-clone.rst', 'output': 'virt-clone.1'},
    {'input': 'virt-xml.rst', 'output': 'virt-xml.1'},
  ]
endif

foreach man_page : man_pages
  custom_target(
    input: man_page['input'],
    output: man_page['output'],
    command: [rst2man_prog, '--strict', '@INPUT@', '@OUTPUT@'],
    install: true,
    install_dir: datadir / 'man' / 'man1',
  )
endforeach
