"""Compile the actual stream guard on macOS, using synthetic host responses."""

import subprocess
import tempfile
from pathlib import Path


def source():
    overlay = Path(__file__).resolve().parent / "prepare_unified.py"
    code = overlay.read_text(encoding="utf-8")
    start = code.index("if (_config.wbRequireSameDesktop &&")
    end = code.index("    // resumeApp and launchApp", start)
    guard = code[start:end]
    return r'''
#import <Foundation/Foundation.h>
@interface Fixture : NSObject
@property BOOL wbRequireSameDesktop;
@property(copy) NSString *appID;
@property(copy) NSString *game;
@property BOOL refused;
@end
@implementation Fixture
- (NSString *)getStringTag:(NSString *)tag {
    return [tag isEqualToString:@"currentgame"] ? self.game : nil;
}
- (void)launchFailed:(NSString *)reason { self.refused = YES; }
- (void)check:(NSString *)serverState {
    Fixture *_config = self, *_callbacks = self, *serverInfoResp = self;
''' + guard + r'''
}
@end
int main(void) {
    @autoreleasepool {
        for (NSNumber *automatic in @[@YES, @NO]) {
            for (NSString *state in @[@"SUNSHINE_SERVER_BUSY", @"SUNSHINE_SERVER_FREE", @""]) {
                for (NSString *game in @[@"42", @" 42\n", @"43", @"0", @"", @"missing"]) {
                    Fixture *fixture = [Fixture new];
                    fixture.appID = @"42";
                    fixture.game = [game isEqual:@"missing"] ? nil : game;
                    fixture.wbRequireSameDesktop = automatic.boolValue;
                    [fixture check:state];
                    BOOL same = [state isEqual:@"SUNSHINE_SERVER_BUSY"] &&
                        ([game isEqual:@"42"] || [game isEqual:@" 42\n"]);
                    if (fixture.refused != (automatic.boolValue && !same)) return 1;
                }
            }
        }
    }
    return 0;
}
'''


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "guard.m"
        path.write_text(source(), encoding="utf-8")
        binary = path.with_suffix("")
        subprocess.run(["xcrun", "clang", "-fobjc-arc", "-framework", "Foundation",
                        str(path), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
