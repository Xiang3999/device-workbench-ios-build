#import <VideoToolbox/VideoToolbox.h>
#import <CoreImage/CoreImage.h>
#import <ImageIO/ImageIO.h>
#import <QuartzCore/QuartzCore.h>
#import "WorkbenchCapture.h"

// The rendering thread continues to use the original AVSampleBufferDisplayLayer.
// An opt-in decoder retains only its latest CVPixelBuffer for AI observation.
static NSObject *captureLock;
static VTDecompressionSessionRef captureSession;
static CVPixelBufferRef latestPixel;
static uint64_t generation;
static uint64_t sequence;
static CFTimeInterval captureTime;
static BOOL captureEnabled;

static NSObject *WBMLCaptureLock(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{ captureLock = [NSObject new]; });
    return captureLock;
}

static void WBMLCaptureResetDecoder(void) {
    if (captureSession) {
        VTDecompressionSessionInvalidate(captureSession);
        CFRelease(captureSession);
        captureSession = NULL;
    }
}

void WBMLCaptureDisable(void) {
    @synchronized(WBMLCaptureLock()) {
        captureEnabled = NO;
        generation++;
        if (latestPixel) CVPixelBufferRelease(latestPixel);
        latestPixel = NULL;
        sequence = 0;
    }
    WBMLCaptureResetDecoder();
}

void WBMLCaptureEnable(void) {
    WBMLCaptureDisable();
    @synchronized(WBMLCaptureLock()) {
        captureEnabled = YES;
    }
    LiRequestIdrFrame();
}

static void WBMLCaptureOutput(void *context, void *source, OSStatus status,
                              VTDecodeInfoFlags flags, CVImageBufferRef image,
                              CMTime pts, CMTime duration) {
    if (status != noErr || !image) return;
    @synchronized(WBMLCaptureLock()) {
        if (!captureEnabled || (uint64_t)(uintptr_t)context != generation) return;
        CVPixelBufferRetain(image);
        if (latestPixel) CVPixelBufferRelease(latestPixel);
        latestPixel = image;
        sequence++;
        captureTime = CACurrentMediaTime();
    }
}

static void WBMLCaptureSubmit(CMSampleBufferRef sample, BOOL isIDR) {
    uint64_t current;
    @synchronized(WBMLCaptureLock()) {
        if (!captureEnabled) return;
        current = generation;
    }
    CMVideoFormatDescriptionRef description = CMSampleBufferGetFormatDescription(sample);
    if (captureSession && !VTDecompressionSessionCanAcceptFormatDescription(captureSession, description)) {
        WBMLCaptureResetDecoder();
    }
    if (!captureSession) {
        if (!isIDR) return;

        NSDictionary *attributes = @{(__bridge NSString *)kCVPixelBufferPixelFormatTypeKey:@(kCVPixelFormatType_32BGRA),
                                     (__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey:@{}};
        VTDecompressionOutputCallbackRecord callback = {WBMLCaptureOutput,(void *)(uintptr_t)current};
        OSStatus status = VTDecompressionSessionCreate(kCFAllocatorDefault, description,
                            NULL, (__bridge CFDictionaryRef)attributes,
                            &callback, &captureSession);
        if (status != noErr) { captureSession = NULL; return; }
        VTSessionSetProperty(captureSession, kVTDecompressionPropertyKey_RealTime, kCFBooleanTrue);
    }
    VTDecodeInfoFlags flags = 0;
    OSStatus result = VTDecompressionSessionDecodeFrame(captureSession, sample,
                            kVTDecodeFrame_EnableAsynchronousDecompression, NULL, &flags);
    if (result != noErr) {
        WBMLCaptureResetDecoder();
        LiRequestIdrFrame();
    }
}

NSDictionary *WBMLCaptureFrame(void) {
    CVPixelBufferRef pixel = NULL;
    uint64_t frameSequence, frameGeneration;
    CFTimeInterval time;
    @synchronized(WBMLCaptureLock()) {
        if (!captureEnabled || !latestPixel) return nil;
        pixel = CVPixelBufferRetain(latestPixel);
        frameSequence = sequence;
        frameGeneration = generation;
        time = captureTime;
    }
    static CIContext *context;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ context = [CIContext contextWithOptions:nil]; });
    CIImage *image = [CIImage imageWithCVPixelBuffer:pixel];
    CGImageRef cg = [context createCGImage:image fromRect:image.extent];
    CVPixelBufferRelease(pixel);
    if (!cg) return nil;
    NSMutableData *bytes = [NSMutableData data];
    CGImageDestinationRef destination = CGImageDestinationCreateWithData((__bridge CFMutableDataRef)bytes, CFSTR("public.jpeg"), 1, NULL);
    BOOL encoded = NO;
    if (destination) {
        CGImageDestinationAddImage(destination, cg, (__bridge CFDictionaryRef)@{(__bridge NSString *)kCGImageDestinationLossyCompressionQuality:@0.78});
        encoded = CGImageDestinationFinalize(destination);
        CFRelease(destination);
    }
    size_t width = CGImageGetWidth(cg), height = CGImageGetHeight(cg);
    CGImageRelease(cg);
    if (!encoded || bytes.length > 6*1024*1024) return nil;
    @synchronized(WBMLCaptureLock()) {
        if (!captureEnabled || frameGeneration != generation) return nil;
    }
    return @{@"jpeg":[bytes base64EncodedStringWithOptions:0],@"sequence":@(frameSequence),
             @"capture_age_ms":@((CACurrentMediaTime()-time)*1000),@"width":@(width),@"height":@(height)};
}

