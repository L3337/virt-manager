project('virt-manager',
  version: '5.1.1',
  meson_version: '>=0.63.0',
)

python = import('python')
python3 = python.find_installation('python3')

prefix = get_option('prefix')
datadir = prefix / get_option('datadir')
bindir = prefix / get_option('bindir')
pkgdir = datadir / get_option('pkgdatadir')
app_command = get_option('app-command')

# figure out if we are building from git
git = run_command('test', '-e', '.git', check: false).returncode() == 0

subdir('scripts')
subdir('man')
subdir('data')
subdir('ui')

install_data(
  [
    'docs/cpu-architecture.md',
    'docs/easy-mode.md',
    'docs/flatpak.md',
    'docs/games-folder.md',
    'docs/gaming.md',
    'docs/windows-easy-mode.md',
  ],
  install_dir: pkgdir / 'docs',
)
subdir('virtinst')
subdir('virtManager')
subdir('po')

bin_data = []
if get_option('install-cli')
  bin_data += [
    {'pkgname': 'virtinst', 'filename': 'virtinstall', 'toolname': 'virt-install'},
    {'pkgname': 'virtinst', 'filename': 'virtclone', 'toolname': 'virt-clone'},
    {'pkgname': 'virtinst', 'filename': 'virtxml', 'toolname': 'virt-xml'},
  ]
endif
bin_data += [
  {'pkgname': 'virtManager', 'filename': 'virtmanager', 'toolname': app_command},
]

foreach bin : bin_data
  custom_target(
    command: [make_bin_wrapper_prog, pkgdir, bin['pkgname'], bin['filename']],
    capture: true,
    output: bin['toolname'],
    install: true,
    install_dir: bindir,
    install_mode: 'rwxr-xr-x',
  )
endforeach

gnome = import('gnome')
gnome.post_install(
  glib_compile_schemas: get_option('compile-schemas'),
  gtk_update_icon_cache: get_option('update-icon-cache'),
)

if get_option('pkgdatadir') != 'virt-manager'
  meson.add_install_script(relocate_locales_prog.full_path(), get_option('pkgdatadir'))
endif

if git
  spec_conf = configuration_data({
    'VERSION': meson.project_version(),
  })

  spec_file = configure_file(
    input: 'virt-manager.spec.in',
    output: '@BASENAME@',
    configuration: spec_conf,
  )

  meson.add_dist_script(meson_dist_prog.full_path(), spec_file)
endif

if get_option('tests').auto()
  use_tests = git
elif get_option('tests').enabled()
  use_tests = true
else
  use_tests = false
endif

if use_tests
  subdir('tests')
endif
