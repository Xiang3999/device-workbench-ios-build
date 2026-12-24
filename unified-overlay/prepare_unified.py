"""Prepare pinned Moonlight as an in-process iOS framework and connect the Flutter shell."""
from pathlib import Path
import sys
import re
import plistlib

root = Path(sys.argv[1]).resolve()
moon = Path(sys.argv[2]).resolve()
overlay = Path(__file__).resolve().parent
limelight = moon / "Limelight"
def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise RuntimeError(f"Missing marker in {path}: {old}")
    path.write_text(text.replace(old,new), encoding="utf-8")

# Pinned upstream uses iOS 27-only APIs unavailable in Xcode 26.
path=limelight/"Stream/VideoDecoderRenderer.m"
edit(path,"    if (@available(iOS 27.0, tvOS 27.0, *)) {","#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 270000\n    if (@available(iOS 27.0, tvOS 27.0, *)) {")
edit(path,"    return [CADisplayLink displayLinkWithTarget:self selector:@selector(displayLinkCallback:)];","#endif\n    return [CADisplayLink displayLinkWithTarget:self selector:@selector(displayLinkCallback:)];")
for name in ("Input/StreamView.m","Input/OnScreenControls.m","ViewControllers/SWRevealViewController.m"):
    path=limelight/name
    text=path.read_text()
    start=text.index("    if (@available(iOS 27.1, *)) {")
    end=text.index("\n    }",start)+len("\n    }")
    path.write_text(text[:start]+"#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100\n"+text[start:end]+"\n#endif"+text[end:])
path=limelight/"ViewControllers/StreamFrameViewController.m"
text=path.read_text()
start=text.index("- (UIVerticalBarBehavior)preferredVerticalBarBehavior API_AVAILABLE(ios(27.1)) {")
end=text.index("\n}",start)+2
path.write_text(text[:start]+"#if __IPHONE_OS_VERSION_MAX_ALLOWED >= 270100\n"+text[start:end]+"\n#endif"+text[end:])

# Separate Moonlight's persistence and state from the Flutter app's UIApplicationDelegate.
for file in limelight.rglob("*"):
    if file.suffix not in {".m",".h"}:
        continue
    text=file.read_text(encoding="utf-8")
    text=re.sub(r"\bAppDelegate\b","WBMLAppDelegate",text)
    text=text.replace('#import "WBMLAppDelegate.h"','#import "AppDelegate.h"')
    text=re.sub(r"\(WBMLAppDelegate\s*\*\)\s*\[\[UIApplication sharedApplication\] delegate\]","[WBMLAppDelegate shared]",text)
    text=re.sub(r"\(WBMLAppDelegate\s*\*\)\s*\[UIApplication sharedApplication\]\.delegate","[WBMLAppDelegate shared]",text)
    text=text.replace("[NSBundle mainBundle]","[NSBundle bundleForClass:WBMLAppDelegate.class]") if file.name=="TemporarySettings.m" else text
    # Use the framework bundle for native control artwork.
    if "[UIImage imageNamed:" in text:
        text=re.sub(r"\[UIImage imageNamed:([^\]]+)\]",r"[UIImage imageNamed:\1 inBundle:[NSBundle bundleForClass:WBMLAppDelegate.class] compatibleWithTraitCollection:nil]",text)
        if '#import "AppDelegate.h"' not in text:
            text='#import "AppDelegate.h"\n'+text
    file.write_text(text,encoding="utf-8")
header=limelight/"AppDelegate.h"
text=header.read_text()
text=text[:text.index("@interface SceneDelegate")]
text=text.replace("@interface WBMLAppDelegate : UIResponder <UIApplicationDelegate>","@interface WBMLAppDelegate : UIResponder <UIApplicationDelegate>\n+ (instancetype)shared;\n@property(nonatomic) BOOL wbResumeRequested;")
header.write_text(text)
app=limelight/"AppDelegate.m"
text=app.read_text()
text=text[:text.index("@implementation SceneDelegate")]
text='#define SDL_MAIN_HANDLED\n#import <SDL3/SDL.h>\n#import <SDL3/SDL_main.h>\n'+text
text=text.replace("@implementation WBMLAppDelegate","""@implementation WBMLAppDelegate
+ (instancetype)shared {
    static WBMLAppDelegate *delegate;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ delegate = [WBMLAppDelegate new]; });
    return delegate;
}""")
text=text.replace("[NSManagedObjectModel mergedModelFromBundles:nil]","[NSManagedObjectModel mergedModelFromBundles:@[[NSBundle bundleForClass:WBMLAppDelegate.class]]]")
app.write_text(text)
# Render the iOS connection entry while optional address-book caches warm up.
entry=root/"flutter/lib/main.dart"
edit(entry,"void runMobileApp() async {", """void runMobileApp() async {
  // Moonlight uses the Runner's native method channel, independent of RustDesk FFI.
  if (isIOS) {
    runApp(const WorkbenchLaunch());
    await WidgetsBinding.instance.endOfFrame;
  }""")
edit(entry,"import 'package:flutter/material.dart';","import 'package:flutter/material.dart';\nimport 'workbench_launch.dart';")
edit(entry,"""  draggablePositions.load();
  await Future.wait([gFFI.abModel.loadCache(), gFFI.groupModel.loadCache()]);
  gFFI.userModel.refreshCurrentUser();
  runApp(App());
  await initUniLinks();""", """  draggablePositions.load();
  if (isIOS) {
    runApp(App());
    await WidgetsBinding.instance.endOfFrame;
  }
  await Future.wait([gFFI.abModel.loadCache(), gFFI.groupModel.loadCache()]);
  gFFI.userModel.refreshCurrentUser();
  if (!isIOS) runApp(App());
  await initUniLinks();""")
# Existing host pairing, discovery and streaming UI remain in use.
main=limelight/"ViewControllers/MainFrameViewController.m"
edit(main, "    [[NSNotificationCenter defaultCenter] removeObserver:self];", """    // The stream posts its one-shot return request while this screen is covered.
    [[NSNotificationCenter defaultCenter] removeObserver:self name:UIApplicationDidBecomeActiveNotification object:nil];
    [[NSNotificationCenter defaultCenter] removeObserver:self name:UIApplicationWillResignActiveNotification object:nil];""")
edit(main, "    TemporaryHost* _selectedHost;", """    TemporaryHost* _selectedHost;
    BOOL _wbOpenInitialHost;
    TemporaryHost *_wbResumeHost;
    NSString *_wbExpectedGame;
    NSData *_wbExpectedCert;
    NSDate *_wbResumeDeadline;""")
edit(main, "    [super viewDidLoad];", """    [super viewDidLoad];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(wbRememberStream:)
        name:@"WBRememberDesktop" object:nil];""")
edit(main, "-(void)beginForegroundRefresh", """- (void)wbRememberStream:(NSNotification *)note {
    if (!note.object || note.object != self.navigationController || !self->_selectedHost) return;
    if (![_streamConfig.appName isEqualToString:@"Desktop"] ||
        !_streamConfig.appID.length || !_streamConfig.serverCert.length) return;
    _wbExpectedCert = [_streamConfig.serverCert copy];
    _wbExpectedGame = [_streamConfig.appID copy];
    _wbResumeDeadline = [NSDate dateWithTimeIntervalSinceNow:30];
}

-(void)beginForegroundRefresh""")
edit(main, """        if (_selectedHost != nil && _selectedHost.pairState == PairStatePaired) {
            [self hostClicked:_selectedHost view:nil];""", """        if (_wbResumeDeadline && UIApplication.sharedApplication.applicationState != UIApplicationStateActive) {
            // The stream controller is popped before the phone becomes active again.
            return;
        }
        if (_selectedHost != nil && _selectedHost.pairState == PairStatePaired) {
            if (_wbResumeDeadline && _wbResumeDeadline.timeIntervalSinceNow > 0 &&
                [_wbExpectedCert isEqualToData:_selectedHost.serverCert]) {
                _wbResumeHost = _selectedHost;
            }
            _wbResumeDeadline = nil;
            [self hostClicked:_selectedHost view:nil];""")
edit(main, '#import "IdManager.h"', '#import "IdManager.h"\n#import "AppDelegate.h"')
edit(main, "    _selectedHost = nil;", """    _wbResumeHost = nil;
    _wbExpectedGame = nil;
    _wbExpectedCert = nil;
    _wbResumeDeadline = nil;
    _selectedHost = nil;""")
edit(main, """                [self updateAppsForHost:host];
                [self->_appManager stopRetrieving];
                [self->_appManager retrieveAssetsFromHost:host];
                [self hideLoadingFrame: nil];""", """                [self updateAppsForHost:host];
                TemporaryHost *requested = self->_wbResumeHost;
                self->_wbResumeHost = nil;
                TemporaryApp *desktop = [self findRunningApp:host];
                BOOL sameSession = !self->_wbExpectedGame ||
                    ([self->_wbExpectedGame isEqualToString:desktop.id] &&
                     [self->_wbExpectedCert isEqualToData:host.serverCert]);
                self->_wbExpectedGame = nil;
                self->_wbExpectedCert = nil;
                // Use fresh server info and the refreshed list. Never resume a different app.
                if (sameSession && requested == host && [hostList count] == 1 &&
                    host.state == StateOnline && host.pairState == PairStatePaired &&
                    host.serverCert.length > 0 && desktop.id.length > 0 &&
                    [desktop.name isEqualToString:@"Desktop"] && !desktop.hidden) {
                    [self hideLoadingFrame:^{
                        if (self->_selectedHost == host && self.view.window &&
                            UIApplication.sharedApplication.applicationState == UIApplicationStateActive &&
                            host.state == StateOnline && host.pairState == PairStatePaired &&
                            [desktop.id isEqualToString:host.currentGame]) {
                            [self appClicked:desktop view:self.view];
                        }
                    }];
                    return;
                }
                [self->_appManager stopRetrieving];
                [self->_appManager retrieveAssetsFromHost:host];
                [self hideLoadingFrame: nil];""")
edit(main, """    if ([hostList count] == 1) {
        [self hostClicked:[hostList anyObject] view:nil];
    }
    else {
        [self updateTitle];
        [self.view addSubview:hostScrollView];
    }""", """    _wbOpenInitialHost = [hostList count] == 1;
    if (_wbOpenInitialHost && [WBMLAppDelegate shared].wbResumeRequested) {
        _wbResumeHost = [hostList anyObject];
    }
    [WBMLAppDelegate shared].wbResumeRequested = NO;
    [self updateTitle];
    [self.view addSubview:hostScrollView];""")
edit(main, "    [super viewDidAppear:animated];", """    [super viewDidAppear:animated];
    // The Flutter presenter must finish its transition before showing a loading modal.
    if (_wbOpenInitialHost) {
        _wbOpenInitialHost = NO;
        if (!_selectedHost && [hostList count] == 1) {
            TemporaryHost *host = [hostList anyObject];
            if (host != _wbResumeHost) _wbResumeHost = nil;
            [self hostClicked:host view:nil];
        } else {
            _wbResumeHost = nil;
        }
    }""")
edit(main, """            while (host.state == StateUnknown) {
                sleep(1);
            }""", """            // Check promptly on a paired LAN, then back off to the usual interval.
            NSTimeInterval discoveryDelay = 0.05;
            NSDate *discoveryDeadline = [NSDate dateWithTimeIntervalSinceNow:10];
            while (host.state == StateUnknown && discoveryDeadline.timeIntervalSinceNow > 0) {
                [NSThread sleepForTimeInterval:discoveryDelay];
                discoveryDelay = MIN(discoveryDelay * 2, 1.0);
            }""")
edit(main, "            if (host.state == StateOffline) {", "            if (host.state == StateOffline || host.state == StateUnknown) {")
edit(main, """    if ([self findRunningApp:app.host]) {
        // If there's a running app, display a menu
        [self appLongClicked:app view:view];
    } else {""", """    TemporaryApp *runningApp = [self findRunningApp:app.host];
    BOOL resumeDesktop = [app.name isEqualToString:@"Desktop"] &&
                         [app.id isEqualToString:runningApp.id] && !app.hidden;
    if (runningApp != nil && !resumeDesktop) {
        [self appLongClicked:app view:view];
    } else {""")
edit(main,"- (void)viewWillAppear:(BOOL)animated","""- (void)wbReturnToWorkbench {
    [[WBMLAppDelegate shared] saveContext];
    [self dismissViewControllerAnimated:YES completion:nil];
}
- (void)viewWillAppear:(BOOL)animated""")
edit(main,"    [super viewWillAppear:animated];","""    [super viewWillAppear:animated];
    UIBarButtonItem *back = [[UIBarButtonItem alloc] initWithTitle:@"Workbench" style:UIBarButtonItemStylePlain target:self action:@selector(wbReturnToWorkbench)];
    UIBarButtonItem *existing = self.navigationItem.leftBarButtonItem;
    if (![existing.title isEqualToString:@"Workbench"]) {
        self.navigationItem.leftBarButtonItems = existing ? @[back, existing] : @[back];
    }""")
# Modern iOS requires requesting the landscape geometry while presenting.
app.write_text(app.read_text()+"""
__attribute__((visibility("default"))) void WBPresentMoonlight(UIViewController *presenter, BOOL resume) {
    if (presenter.presentedViewController) return;
    WBMLAppDelegate *delegate = [WBMLAppDelegate shared];
    delegate.window = presenter.view.window;
    delegate.wbResumeRequested = resume;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        SDL_SetMainReady();
        [delegate application:UIApplication.sharedApplication didFinishLaunchingWithOptions:nil];
    });
    NSBundle *bundle = [NSBundle bundleForClass:WBMLAppDelegate.class];
    UIStoryboard *storyboard = [UIStoryboard storyboardWithName:(UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad ? @"iPad" : @"iPhone") bundle:bundle];
    UIViewController *view = [storyboard instantiateInitialViewController];
    view.modalPresentationStyle = UIModalPresentationFullScreen;
    [presenter presentViewController:view animated:!resume completion:^{
        if (@available(iOS 16.0,*)) {
            [view setNeedsUpdateOfSupportedInterfaceOrientations];
            [view.view.window.windowScene requestGeometryUpdateWithPreferences:[[UIWindowSceneGeometryPreferencesIOS alloc] initWithInterfaceOrientations:UIInterfaceOrientationMaskLandscape] errorHandler:^(NSError *error){ NSLog(@"Moonlight orientation: %@",error); }];
        }
    }];
}
""")
# Restrict native UI to landscape, leaving Flutter's existing supported orientations intact.
reveal=limelight/"ViewControllers/SWRevealViewController.m"
edit(reveal,"const int FrontViewPositionNone = 0xff;","""const int FrontViewPositionNone = 0xff;
- (UIInterfaceOrientationMask)supportedInterfaceOrientations { return UIInterfaceOrientationMaskLandscape; }
- (UIInterfaceOrientation)preferredInterfaceOrientationForPresentation { return UIInterfaceOrientationLandscapeRight; }
""")
# App-specific discovery permission.
info=root/"flutter/ios/Runner/Info.plist"
data=plistlib.loads(info.read_bytes())
data["NSBonjourServices"]=list(dict.fromkeys(data.get("NSBonjourServices",[])+["_nvstream._tcp"]))
data["UIApplicationSupportsIndirectInputEvents"]=True
info.write_bytes(plistlib.dumps(data,sort_keys=False))
dart=root/"flutter/lib/mobile/pages/connection_page.dart"
edit(dart,"import 'package:flutter/material.dart';","import 'package:flutter/material.dart';\nimport 'package:flutter/services.dart';") if "package:flutter/services.dart" not in dart.read_text() else None
home=dart.read_text(encoding="utf-8")
start=home.index("  Widget _workbenchHeader() {")
end=home.index("  /// Callback for the connect button.", start)
home_ui=(overlay/"workbench_home.dart.inc").read_text(encoding="utf-8-sig")
launch=entry.with_name("workbench_launch.dart")
launch.write_text("""import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

class WorkbenchLaunch extends StatelessWidget {
  const WorkbenchLaunch({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: ThemeData.light(useMaterial3: true),
      darkTheme: ThemeData.dark(useMaterial3: true),
      home: Scaffold(
        appBar: AppBar(centerTitle: true, title: const Text('Device Workbench')),
        body: const SafeArea(
          top: false,
          child: SingleChildScrollView(
            padding: EdgeInsets.fromLTRB(10, 2, 10, 0),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              WorkbenchHeader(),
              LinearProgressIndicator(minHeight: 2),
            ]),
          ),
        ),
      ),
    );
  }
}

class WorkbenchHeader extends StatefulWidget {
  const WorkbenchHeader({super.key});

  @override
  State<WorkbenchHeader> createState() => _WorkbenchHeaderState();
}

class _WorkbenchHeaderState extends State<WorkbenchHeader> {
""" + home_ui.replace("  Widget _workbenchHeader() {","  @override\n  Widget build(BuildContext context) {") + "}\n", encoding="utf-8")
home=home[:start]+"  Widget _workbenchHeader() => const WorkbenchHeader();\n\n"+home[end:]
dart.write_text("import '../../workbench_launch.dart';\n"+home,encoding="utf-8")
swift=root/"flutter/ios/Runner/AppDelegate.swift"
edit(swift,"    GeneratedPluginRegistrant.register(with: self)","""    GeneratedPluginRegistrant.register(with: self)
    if let controller = window?.rootViewController as? FlutterViewController {
      let channel = FlutterMethodChannel(name: "deviceworkbench/moonlight", binaryMessenger: controller.binaryMessenger)
      channel.setMethodCallHandler { [weak controller] call, result in
        if call.method == "identity" {
          result(WBGenerateTLSIdentity())
          return
        }
        guard (call.method == "open" || call.method == "resume"), let controller = controller else {
          result(FlutterMethodNotImplemented)
          return
        }
        WBPresentMoonlight(controller, call.method == "resume")
        result(nil)
      }
    }""")
bridging=root/"flutter/ios/Runner/Runner-Bridging-Header.h"
bridging.write_text(bridging.read_text()+'\n#import <UIKit/UIKit.h>\nvoid WBPresentMoonlight(UIViewController *presenter, BOOL resume);\nNSDictionary *WBGenerateTLSIdentity(void);\n')

# Add a native AI-only decoded frame branch without changing the display renderer.
for filename in ("WorkbenchCapture.h", "WorkbenchCapture.inc"):
    (limelight/"Stream"/filename).write_text((overlay/filename).read_text(encoding="utf-8-sig"))
renderer=limelight/"Stream/VideoDecoderRenderer.m"
edit(renderer,'#import "StreamView.h"','#import "StreamView.h"\n#import "WorkbenchCapture.inc"')
edit(renderer,"    [self->displayLayer enqueueSampleBuffer:sampleBuffer];","    [self->displayLayer enqueueSampleBuffer:sampleBuffer];\n    WBMLCaptureSubmit(sampleBuffer, du->frameType == FRAME_TYPE_IDR);")


# Add a user-selected LAN TLS option to the existing RustDesk session bridge.
bridge=root/"flutter/lib/mobile/pages/workbench_bridge.dart"
edit(bridge,"import 'package:flutter/foundation.dart';","import 'package:flutter/foundation.dart';\nimport 'package:flutter/services.dart';")
edit(bridge,"import '../../common.dart';\n","")
edit(bridge,"  String? _token;","  String? _token;\n  String? fingerprint;\n  String? _allowedAddress;")
edit(bridge,"  Future<String> start() async {","  Future<String> start({String? lanHost}) async {")
edit(bridge,"    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, port);",'''    final HttpServer server;
    if (lanHost != null && lanHost.isNotEmpty) {
      final address = InternetAddress.tryParse(lanHost);
      if (address == null || address.type != InternetAddressType.IPv4 || address.isLoopback) {
        throw ArgumentError('Enter the local Windows IPv4 address');
      }
      final identity = await const MethodChannel('deviceworkbench/moonlight').invokeMapMethod<String, dynamic>('identity');
      if (identity == null) throw StateError('Could not create temporary TLS identity');
      final security = SecurityContext(withTrustedRoots: false);
      security.useCertificateChainBytes(utf8.encode(identity['certificate'] as String));
      security.usePrivateKeyBytes(utf8.encode(identity['private_key'] as String));
      server = await HttpServer.bindSecure(InternetAddress.anyIPv4, 8769, security);
      fingerprint = identity['fingerprint'] as String;
      _allowedAddress = address.address;
    } else {
      server = await HttpServer.bind(InternetAddress.loopbackIPv4, port);
    }''')
edit(bridge,"    _token = null;","    _token = null;\n    fingerprint = null;\n    _allowedAddress = null;")
edit(bridge,"    final response = request.response;","""    final response = request.response;
    if (_allowedAddress != null && request.connectionInfo?.remoteAddress.address != _allowedAddress) {
      await _json(response, 403, {'error': 'Host address is not authorized'});
      return;
    }""")
remote=root/"flutter/lib/mobile/pages/remote_page.dart"
edit(remote,"      final approved = await showDialog<bool>",'''      String lanHost = "";
      final approved = await showDialog<bool>''')
edit(remote,"        content: const Text('A paired USB computer can read desktop frames and send input to this active RustDesk session. You can stop access at any time.'),",'''        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text('A paired USB computer can read frames and send input. For encrypted LAN access, specify the approved Windows IPv4 address.'),
            TextField(
              onChanged: (value) => lanHost = value,
              keyboardType: TextInputType.text,
              decoration: const InputDecoration(labelText: 'LAN host (optional)'),
            ),
          ],
        ),''')
edit(remote,"      if (approved != true || !mounted) return;\n      final token = await bridge.start();",'''      lanHost = lanHost.trim();
      if (approved != true || !mounted) return;
      final token = await bridge.start(lanHost: lanHost);''')
edit(remote,"        title: const Text('USB AI access enabled'),\n        content: SelectableText(token),",'''        title: Text(bridge.fingerprint == null ? 'USB AI access enabled' : 'TLS AI access enabled'),
        content: SelectableText(bridge.fingerprint == null ? token : '$token\\n${bridge.fingerprint}'),''')


