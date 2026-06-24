import sounddevice as sd
import numpy as np
import time
import subprocess
import smtplib
import os
import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
import cv2
import yaml
import smbus
import sys

bee = ""
with open('/boot/firmware/bee.yml', encoding='utf-8')as f:
    bee = yaml.safe_load(f)
# DEBUG = True if ( bee['System']['debug'] == 1 ) else False
DEBUG = False
if( len(sys.argv) >= 2 ): 
    if( sys.argv[1] == "-debug" or sys.argv[1] == "-d" ): 
        DEBUG = True
        print("<DebugMode> web usage: python3 -m http.server 3000")
        with open('bee.yml', encoding='utf-8')as f:
            bee = yaml.safe_load(f)
    else:
        print("usage: /home/iwalab/mp/bin/python3 " + sys.argv[0] + " [-debug|-d]")
MAX_VOLUME = 0.01 # デバッグ用：プログラムを実行してから最大の音量を記録しておく

VOLUME_THRESHOLD = bee['System']['volume'] # 音量のしきい値
RECORD_DURATION = bee['System']['time']      # 録画時間
skip_frames = 10         # 最初にスキップするフレーム数
frame_count = 0          # フレームカウント
flag = True              # 音の検出フラグ
stream = None            # 音の監視用ストリーム
last_record_time = 0     # 最後に録画した時間
MIN_SIZE = bee['System']['minsize']
MAX_SIZE = bee['System']['maxsize']
RATIO = bee['System']['ratio']
LEFTX = bee['Triming']['leftX']
TOPY = bee['Triming']['topY']
RIGHTX = bee['Triming']['rightX']
BOTTOMY = bee['Triming']['bottomY']

sound = False

#I2C設定
bus = smbus.SMBus(1)
address_adt7410 = 0x48
register_adt7410 = 0x00
configration_adt7410 = 0x03

# メール設定
stmp_server = "smtp.gmail.com"
stmp_port = 587
stmp_user = bee['System']['Gmail']
stmp_password = bee['System']['GmailKey']
to_address = bee['System']['SendAddr']
from_address = stmp_user
subject = "録画ファイル"


#VideoCaptureオブジェクト取得
cap = cv2.VideoCapture(bee['System']['Camera'])

#録画フォーマット
"""
width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
fps = int(cap.get(cv2.CAP_PROP_FPS))
codec = cv2.VideoWriter_fourcc(*'mp4v')
"""


def get_temperature():
    try:
        word_data = bus.read_word_data(address_adt7410, register_adt7410)
        data = (word_data & 0xff00) >> 8 | (word_data & 0xff) << 8
        data = data >> 3
        return data / 16.0
    except Exception as e:
        return 0.0

#録画する
def recording():
    global last_record_time,cap
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    #width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    #height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    width = RIGHTX - LEFTX
    height = BOTTOMY - TOPY
    filepath = "beevideo/bee_"+timestamp+".mp4"
    fps = int(cap.get(cv2.CAP_PROP_FPS))
    codec = cv2.VideoWriter_fourcc(*'mp4v')
    video = cv2.VideoWriter(filepath,codec,fps,(width,height))
    start_time = time.time()
    last_record_time = start_time
    print("録画開始")
    while(True):
        elapsed_time = time.time() - start_time
        if elapsed_time > RECORD_DURATION:
            break
        ret,frame = cap.read()
        #フレームのトリミング
        frame = frame[0:480,170:570]
        video.write(frame)
    video.release()
    return filepath

def send_email(filepath,temperature):
    """録画が終わった後にファイルを添付してメールを送信する関数"""

    body = f"""
<html>
    <body>
        <h1>録画が完了しました。</h1>
        <p>録画されたファイルを添付します。</p>
    <p><b>現在の気温は{temperature:.1f} ℃です。</b></p>
    </body>
</html>"""

    filename = os.path.basename(filepath)
    msg = MIMEMultipart()
    msg["Subject"] = subject
    msg["From"] = from_address
    msg["To"] = to_address
    msg.attach(MIMEText(body, "html"))

    with open(filepath, "rb") as f:
        mb = MIMEApplication(f.read())

    mb.add_header("Content-Disposition", "attachment", filename=filename)
    msg.attach(mb)

    s = smtplib.SMTP(stmp_server, stmp_port)
    s.starttls()
    s.login(stmp_user, stmp_password)
    s.sendmail(from_address, to_address, msg.as_string())
    if os.path.exists(filepath):
        os.remove(filepath)
    s.quit()

    print("Eメールを送信しました。")


def sound_callback(indata, frames, time_info, status):
    global flag, stream, frame_count, last_record_time,sound,MAX_VOLUME
    # 最初のskip_framesフレームをスキップ
    if frame_count < skip_frames:
        frame_count += 1
        sound=False
        return

    # 音量の計算
    volume_norm = np.linalg.norm(indata) / len(indata)
    # if DEBUG: print(volume_norm)
    if( volume_norm > MAX_VOLUME ) : MAX_VOLUME = volume_norm

    # 現在時刻を取得
    current_time = time.time()

    # 最後に録画を開始してから10秒未満の場合、録画をしない
    if current_time - last_record_time < 10:
        sound=False
        return

    # 音量がしきい値を超えた場合、録画を開始
    if volume_norm > VOLUME_THRESHOLD and flag:
        sound=True
    else:
        sound=False
    return

def start_monitoring():
    global stream, frame_count, flag

    # 監視開始前に変数をリセット
    frame_count = 0  # フレームカウントをリセット
    flag = True      # 音検出フラグをリセット

    # 録音ストリームを開始する
    loop = 3
    for i in range(loop):
        try:
            stream = sd.InputStream(callback=sound_callback)
            stream.start()
            print("Monitoring for sound...")
            return
    #マイクにアクセスできないときの処理
        except sd.PortAudioError as e:
            print("オーディオにアクセスできません")
            if i < loop-1:
                print("再アクセス中...")
                time.sleep(1)
            else:
                print("オーディオにアクセスできませんでした")
                raise    

try:
    print("start")
    avg = None
    start_monitoring()

    while(True):
        #now = datetime.datetime.now()
        #if 5 <= now.hour < 18:
        #    time.sleep(60)
        #    continue
        #print(sound)
        #フレームを取得
        ret, frame = cap.read()
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        
        #フレームのトリミング
        frame = frame[LEFTX:RIGHTX,TOPY:BOTTOMY]
        
        if not ret:
            print("not capture")
            break
            
        #動体検知処理
        #グレースケールに変換
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # 比較用にフレームの切り出し保存
        if avg is None:
            avg = gray.copy().astype("float")
            continue

        #現在のフレームと移動平均との差を計算
        cv2.accumulateWeighted(gray, avg, 0.5)
        frameDelta = cv2.absdiff(gray, cv2.convertScaleAbs(avg))

        #画像を２値化する
        thresh = cv2.threshold(frameDelta, 3, 255, cv2.THRESH_BINARY)[1]

        #輪郭を抽出する
        contours = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]

        # 差分があった点を画面に描く
        for target in contours:
            x, y, w, h = cv2.boundingRect(target)
            if (w < MIN_SIZE or w > MAX_SIZE) or not sound: continue #条件以下の変更点は除外
            if ((w/h) > (1 + RATIO)) or ((w/h) < (1 - RATIO)) : continue #縦横比が規定値以下なら
            if DEBUG: print(w, h, (w/h), MAX_VOLUME)
            
            #動体の位置を描画
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0,255,0), 2)
            
            #写真を撮る
            # cv2.imwrite("test/test_"+timestamp+".jpg",frame)
            if DEBUG: cv2.imwrite("test.jpg",frame)
            if DEBUG: cv2.imwrite("avg.jpg",avg)
            if DEBUG: cv2.imwrite("gray.jpg",gray)
            if DEBUG: cv2.imwrite("bin.jpg",thresh)
            #動画を撮ってメールで送信
            if not DEBUG: send_email(recording(),get_temperature())
        
        #画像表示
        if DEBUG: cv2.imshow("Frame", frame)
        
        #コマンドで写真撮影
        """
        subprocess.run(['fswebcam','-r','680x480','-F','100','test/test.jpg'])
        time.sleep(0.1)
        """
        #cv2.imwrite("test/test_"+timestamp+"+.jpg",frame)
        #キーボード入力処理
        key = cv2.waitKey(1)
        if key == 13: #enterキーの場合処理を抜ける
            break
        avg = gray.copy().astype("float") # 前の画像を保存

    #カメラデバイスクローズ
    cap.release()

    #ウィンドウクローズ
    cv2.destroyAllWindows()
finally:
    stream.stop()
    stream.close()
