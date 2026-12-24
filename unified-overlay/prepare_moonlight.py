from pathlib import Path
import sys

root = Path(sys.argv[1])
overlay = Path(__file__).resolve().parent
path = root / "Limelight/ViewControllers/StreamFrameViewController.m"
source = path.read_text(encoding="utf-8")
def insert(marker, replacement):
    global source
    assert source.count(marker) == 1, marker
    source = source.replace(marker, replacement)
insert('#include <Limelight.h>', '#include <Limelight.h>\n#if !TARGET_OS_TV\n#import "WorkbenchBridge.h"\n#endif')
insert('    ControllerSupport *_controllerSupport;', '''#if !TARGET_OS_TV
    WorkbenchBridge *_wbBridge;
    UIButton *_wbButton;
    BOOL _wbReady;
#endif
    ControllerSupport *_controllerSupport;''')
methods = (overlay / "WorkbenchController.inc").read_text(encoding="utf-8-sig")
insert('- (void)applicationDidEnterBackground:(UIApplication *)application {', '''- (void)applicationDidEnterBackground:(UIApplication *)application {
    if (_wbReady && self.parentViewController) {
        [[NSNotificationCenter defaultCenter] postNotificationName:@"WBRememberDesktop"
                                                            object:self.navigationController];
    }''')
insert('        [Utils addHelpOptionToDialog:conTermAlert];', '''        [Utils addHelpOptionToDialog:conTermAlert];
        if ([self.streamConfig.appName isEqualToString:@"Desktop"]) {
            [conTermAlert addAction:[UIAlertAction actionWithTitle:@"重新连接桌面"
                style:UIAlertActionStyleDefault handler:^(UIAlertAction *action) {
                    [[NSNotificationCenter defaultCenter] postNotificationName:@"WBRememberDesktop"
                                                                        object:self.navigationController];
                    [self returnToMainFrame];
                }]];
        }''')
insert('- (void)viewDidAppear:(BOOL)animated', methods + '\n- (void)viewDidAppear:(BOOL)animated')
insert('    if (parent == nil) {', '''    if (parent == nil) {
#if !TARGET_OS_TV
        _wbReady = NO;
        [self wbStop];
#endif''')
for signature in ('- (void) returnToMainFrame {', '- (void)applicationWillResignActive:(NSNotification *)notification {'):
    insert(signature, signature + '\n#if !TARGET_OS_TV\n    [self wbStop];\n#endif')
insert('- (void)connectionTerminated:(int)errorCode {', '''- (void)connectionTerminated:(int)errorCode {
#if !TARGET_OS_TV
    dispatch_async(dispatch_get_main_queue(), ^{
        self->_wbReady = NO;
        [self wbStop];
    });
#endif''')
insert('- (void) videoContentShown {', '''- (void) videoContentShown {
#if !TARGET_OS_TV
    dispatch_async(dispatch_get_main_queue(), ^{ [self wbShow]; });
#endif''')
path.write_text(source, encoding="utf-8")
(path.parent / "WorkbenchBridge.h").write_text((overlay / "WorkbenchBridge.h").read_text(encoding="utf-8-sig"))

