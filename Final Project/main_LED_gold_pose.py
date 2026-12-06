            elif raw != self.pending:
                self.pending, self.pending_since = raw, now
            elif now-self.pending_since >= args.confirm:
                self.pose = raw
                self.phase = now
                self.pending = None
        self.updated = now


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--camera', type=int, default=0)
    p.add_argument('--channel', type=int, choices=range(16), default=15)
    p.add_argument('--hold', type=float, default=2)
    p.add_argument('--fade', type=float, default=5)
    p.add_argument('--period', type=float, default=6)
    p.add_argument('--minimum', type=float, default=.15)
    p.add_argument('--confirm', type=float, default=.25)
    p.add_argument('--lost-grace', type=float, default=1.5)
    p.add_argument('--hsv-low', type=int, nargs=3, default=[8,45,35])
    p.add_argument('--hsv-high', type=int, nargs=3, default=[45,255,255])
    p.add_argument('--min-area', type=float, default=250)
    p.add_argument('--min-aspect', type=float, default=1.15)
    p.add_argument('--lying-angle', type=float, default=30)
    p.add_argument('--standing-angle', type=float, default=60)
    p.add_argument('--roi', type=int, nargs=4, metavar=('X','Y','W','H'))
    p.add_argument('--preview', action='store_true')
    p.add_argument('--detect-only', action='store_true', help='Do not initialize LED hardware')
    args = p.parse_args()
    if not (min(args.hold,args.fade,args.confirm,args.lost_grace)>=0 and args.lost_grace<=args.hold and args.period>0 and 0<=args.minimum<=1 and args.min_area>0 and args.min_aspect>=1 and 0<=args.lying_angle<args.standing_angle<=90):
        p.error('Invalid timing, brightness, area or angle')
    if any(not 0<=a<=b<=limit for a,b,limit in zip(args.hsv_low,args.hsv_high,[179,255,255])):
        p.error('Invalid HSV range')
    if args.roi and (min(args.roi[:2])<0 or min(args.roi[2:])<=0):
        p.error('Invalid ROI')
    stop = threading.Event()
    lock = threading.Lock()
    room = Room()
    pca = i2c = led = cap = worker = None
    errors = []

    def pwm():
        previous = None
        duty_old = None
        try:
            while not stop.is_set():
                with lock:
                    state, level = room.level(time.monotonic(), args)
                duty = round(65535 * level**2)
                if led is not None and duty != duty_old:
                    led.duty_cycle = duty
                    duty_old = duty
                if previous != state:
                    print(f'State: {state} | brightness {level:.0%}', flush=True)
                    previous = state
                stop.wait(.02)
        except Exception as exc:
            errors.append(exc)
            stop.set()

    try:
        if not args.detect_only:
            import board
            from adafruit_pca9685 import PCA9685
            i2c = board.I2C()
            pca = PCA9685(i2c, address=0x40)
            pca.frequency = 1000
            led = pca.channels[args.channel]
            led.duty_cycle = 0
        cap = cv2.VideoCapture(args.camera)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        if not cap.isOpened():
            raise RuntimeError('Could not open camera')
        worker = threading.Thread(target=pwm, daemon=True)
        worker.start()
        print('Gold pose test ready. Ctrl+C or q (preview) to stop.', flush=True)
        last_log = -math.inf
        while not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError('Camera frame unavailable')
            raw, area, angle, view, mask = detect(frame, args)
            now = time.monotonic()
            with lock:
                room.update(raw, now, args)
                state, level = room.level(now, args)
            angle_text = '--' if angle is None else f'{angle:.1f}'
            status = f'{raw} | angle {angle_text} | area {area:.0f}'
            if now-last_log >= 1:
                print(f'{status} | LED {state} {level:.0%}', flush=True)
                last_log = now
            if args.preview:
                cv2.putText(view,status,(8,25),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),2)
                cv2.putText(view,f'{state} {level:.0%}',(8,50),cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
                cv2.imshow('Living Pagoda - pose',view)
                cv2.imshow('Gold mask',mask)
                if cv2.waitKey(1)&0xFF == ord('q'):
                    break
        if errors:
            raise RuntimeError(f'LED worker: {errors[0]}')
    except KeyboardInterrupt:
        print('Stopping...',flush=True)
    finally:
        stop.set()
        if worker is not None:
            worker.join()
        if cap is not None:
            cap.release()
        if led is not None:
            led.duty_cycle = 0
        if pca is not None:
            pca.deinit()
        if i2c is not None:
            i2c.deinit()
        if args.preview:
            cv2.destroyAllWindows()


if __name__ == '__main__':
    main()
