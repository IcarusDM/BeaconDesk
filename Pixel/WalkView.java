package local.beacondesk.receiver;

import android.content.Context;
import android.graphics.*;
import android.view.View;

/** North-up sketch of the walking loop: PC in the middle, spots to visit, and you. */
final class WalkView extends View {
    private final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);

    WalkView(Context context){ super(context); }

    @Override protected void onMeasure(int width,int height){
        int side=MeasureSpec.getSize(width);
        setMeasuredDimension(side,side);
    }

    @Override protected void onDraw(Canvas canvas){
        WalkGuide guide=RangingService.guide;
        float mid=getWidth()/2f, scale=mid/80f, dot=getWidth()/45f;
        synchronized(guide){
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(Color.parseColor("#14263a"));
            canvas.drawCircle(mid,mid,mid,paint);
            paint.setColor(Color.parseColor("#a1bacb"));
            paint.setTextSize(dot*2);
            paint.setTextAlign(Paint.Align.CENTER);
            canvas.drawText("N",mid,dot*2.4f,paint);
            canvas.drawRect(mid-dot,mid-dot,mid+dot,mid+dot,paint);
            canvas.drawText("PC / start",mid,mid+dot*3.4f,paint);
            for(int i=0;i<WalkGuide.COUNT;i++){
                float x=mid+(float)WalkGuide.SPOTS[i][0]*scale, y=mid-(float)WalkGuide.SPOTS[i][1]*scale;
                paint.setColor(Color.parseColor(guide.done[i]?"#3fbf7f":i==guide.target?"#ffd34d":"#54697f"));
                canvas.drawCircle(x,y,i==guide.target?dot*1.7f:dot,paint);
            }
            if(!guide.centered)return;
            // Far away, the blue dot waits at the edge in the right direction.
            double away=Math.hypot(guide.east,guide.north), shrink=away>74?74/away:1;
            float x=mid+(float)(guide.east*shrink)*scale, y=mid-(float)(guide.north*shrink)*scale;
            if(guide.target>=0){
                paint.setColor(Color.parseColor("#ffd34d"));
                paint.setStrokeWidth(dot/2);
                canvas.drawLine(x,y,mid+(float)WalkGuide.SPOTS[guide.target][0]*scale,
                    mid-(float)WalkGuide.SPOTS[guide.target][1]*scale,paint);
            }
            paint.setColor(Color.parseColor("#4d9bff"));
            canvas.drawCircle(x,y,dot*1.5f,paint);
        }
    }
}
