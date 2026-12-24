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
metrics = (overlay / "StartupClock.inc").read_text(encoding="utf-8-sig")
insert('#import "StreamFrameViewController.h"', '#import "StreamFrameViewController.h"\n#import <AVFoundation/AVFoundation.h>\n'+metrics)
insert('    BOOL _wbReady;', '    BOOL _wbReady;\n    BOOL _wbMeasured;')
methods = methods.replace('    _wbReady = YES;', '''    _wbReady = YES;
    if (WBPhoneTiming()) [self wbCheckPresentation:240];''')
methods += """
- (void)wbCheckPresentation:(NSInteger)remaining {
    if (_wbMeasured || !_wbReady || remaining <= 0 || !self.view.window) return;
    for (CALayer *layer in self->_streamView.layer.sublayers) {
        if (![layer isKindOfClass:AVSampleBufferDisplayLayer.class] || layer.hidden) continue;
        AVSampleBufferDisplayLayer *video = (AVSampleBufferDisplayLayer *)layer;
        if (![video respondsToSelector:@selector(isReadyForDisplay)] || !video.readyForDisplay) continue;
        _wbMeasured = YES;
        int64_t ready = WBPhoneMs();
        // Two display intervals allow the newly unhidden layer to be composited.
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 34 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
            if (self->_wbReady && self.view.window && !video.hidden && video.readyForDisplay) {
                WBShowPhoneTiming(self.view, ready, WBPhoneMs());
            }
        });
        return;
    }
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 16 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
        [self wbCheckPresentation:remaining - 1];
    });
}
"""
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

