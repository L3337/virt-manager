fs = import('fs')

desktop_conf = configuration_data()
desktop_conf.set('APP_COMMAND', get_option('app-command'))
desktop_file = configure_file(
  input: 'io.github.l3337.virt-manager.desktop.in',
  output: 'io.github.l3337.virt-manager.desktop.in',
  configuration: desktop_conf,
)

metainfo_file = files('io.github.l3337.virt-manager.metainfo.xml.in')

install_data(
  'io.github.l3337.virt-manager.gschema.xml',
  install_dir: datadir / 'glib-2.0' / 'schemas',
)

if get_option('install-cli')
  bash_completion_template = files('bash-completion.sh.in')

  foreach script: ['virt-install', 'virt-clone', 'virt-xml']
    name = fs.name(script)
    configure_file(
      input: bash_completion_template,
      output: name,
      configuration: {'SCRIPTNAME': name},
      install: true,
      install_dir: datadir / 'bash-completion' / 'completions',
    )
  endforeach
endif

install_data(
  'style.css',
  install_dir: pkgdir,
)

subdir('icons')
