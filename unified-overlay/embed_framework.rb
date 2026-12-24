require 'xcodeproj'
require 'pathname'
require 'fileutils'

moon = Pathname.new(ARGV.fetch(0)).realpath
root = Pathname.new(ARGV.fetch(1)).realpath
action = ARGV.fetch(2)
if action == 'framework'
  project = Xcodeproj::Project.open(moon/'Moonlight.xcodeproj')
  target = project.targets.find { |t| t.name == 'Moonlight' }
  target.product_type = 'com.apple.product-type.framework'
  target.product_reference.path = 'WorkbenchMoonlight.framework'
  target.product_reference.explicit_file_type = 'wrapper.framework'
  target.product_name = 'WorkbenchMoonlight'
  target.source_build_phase.files.select { |f| f.file_ref.path == 'main.m' }.each(&:remove_from_project)
  target.resources_build_phase.files.select { |f| ['Launch Screen.xib','InfoPlist.strings'].include?(f.file_ref.display_name) }.each(&:remove_from_project)
  target.add_system_frameworks(["VideoToolbox", "CoreImage", "ImageIO", "QuartzCore"])
  target.build_configurations.each do |config|
    settings = config.build_settings
    settings.delete('INFOPLIST_FILE')
    settings.delete('ASSETCATALOG_COMPILER_APPICON_NAME')
    settings.delete('SWIFT_OBJC_BRIDGING_HEADER')
    settings.merge!('PRODUCT_NAME'=>'WorkbenchMoonlight',
      'PRODUCT_BUNDLE_IDENTIFIER'=>'org.deviceworkbench.client.moonlight',
      'GENERATE_INFOPLIST_FILE'=>'YES','DEFINES_MODULE'=>'NO',
      'WRAPPER_EXTENSION'=>'framework','MACH_O_TYPE'=>'mh_dylib',
      'SKIP_INSTALL'=>'YES','IPHONEOS_DEPLOYMENT_TARGET'=>'15.0',
      'DYLIB_INSTALL_NAME_BASE'=>'@rpath',
      'LD_DYLIB_INSTALL_NAME'=>'@rpath/WorkbenchMoonlight.framework/WorkbenchMoonlight')
  end
  project.save
else
  project = Xcodeproj::Project.open(root/'flutter/ios/Runner.xcodeproj')
  target = project.targets.find { |t| t.name == 'Runner' }
  framework = Pathname.new(ARGV.fetch(3)).realpath
  staged = root/'flutter/ios/WorkbenchFrameworks'/framework.basename
  FileUtils.mkdir_p(staged.dirname)
  raise "Framework staging destination already exists: #{staged}" if staged.exist?
  FileUtils.cp_r(framework, staged, preserve: true)
  sdl = staged.dirname/'SDL3.framework'
  FileUtils.mv(staged/'Frameworks/SDL3.framework', sdl)
  relative = staged.relative_path_from(root/'flutter/ios')
  ref = project.main_group.new_file(relative.to_s)
  ref.source_tree = 'SOURCE_ROOT'
  target.frameworks_build_phase.add_file_reference(ref)
  target.build_configurations.each do |config|
    settings = config.build_settings
    paths = Array(settings.fetch('FRAMEWORK_SEARCH_PATHS', '$(inherited)'))
    settings['FRAMEWORK_SEARCH_PATHS'] = (paths + ['$(PROJECT_DIR)/WorkbenchFrameworks']).uniq
  end
  phase = target.copy_files_build_phases.find { |p| p.name == 'Embed Frameworks' } || target.new_copy_files_build_phase('Embed Frameworks')
  phase.dst_subfolder_spec = '10'
  sdl_ref = project.main_group.new_file(sdl.relative_path_from(root/'flutter/ios').to_s)
  sdl_ref.source_tree = 'SOURCE_ROOT'
  [ref, sdl_ref].each do |embedded_ref|
    build_file = phase.add_file_reference(embedded_ref)
    build_file.settings = {'ATTRIBUTES'=>['CodeSignOnCopy','RemoveHeadersOnCopy']}
  end
  project.save
end



