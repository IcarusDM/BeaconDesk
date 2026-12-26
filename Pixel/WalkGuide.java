package local.beacondesk.receiver;

/** Where to stand next so signals are heard from all sides of the PC. Works without the PC link. */
final class WalkGuide {
    static final int GOOD=15, USABLE=35, ARRIVE_LIMIT=20, COUNT=16;
    /** Metres east and north of the centre: an inner loop of eight, then an outer one. */
    static final double[][] SPOTS=new double[COUNT][];
    static {
        for(int i=0;i<COUNT;i++){
            double radius=i<8?30:60, angle=Math.toRadians(i%8*45+(i<8?0:22.5));
            SPOTS[i]=new double[]{radius*Math.sin(angle),radius*Math.cos(angle)};
        }
    }
    final boolean[] done=new boolean[COUNT];
    double centerLat, centerLon, east, north;
    boolean centered;
    int target=-1;

    void reset(){
        java.util.Arrays.fill(done,false);
        centered=false;
        target=-1;
    }

    void center(double lat,double lon){
        // A moved PC starts a new loop.
        if(centered && Math.abs(lat-centerLat)<0.0001 && Math.abs(lon-centerLon)<0.0001)return;
        reset();
        centerLat=lat;
        centerLon=lon;
        centered=true;
    }

    void update(double lat,double lon,double accuracy){
        if(!centered){
            if(accuracy>ARRIVE_LIMIT)return;
            center(lat,lon);
        }
        east=(lon-centerLon)*111195*Math.cos(Math.toRadians(centerLat));
        north=(lat-centerLat)*111195;
        if(accuracy<=ARRIVE_LIMIT)
            for(int i=0;i<COUNT;i++)if(distance(i)<=Math.max(10,accuracy))done[i]=true;
        if(target<0 || done[target])pick();
    }

    /** Nearest open spot, finishing the inner loop first. The target then holds until reached. */
    private void pick(){
        target=-1;
        for(int start=0;start<COUNT && target<0;start+=8)
            for(int i=start;i<start+8;i++)
                if(!done[i] && (target<0 || distance(i)<distance(target)))target=i;
    }

    void skip(){
        if(target<0)return;
        done[target]=true;
        pick();
    }

    double distance(int i){ return Math.hypot(SPOTS[i][0]-east,SPOTS[i][1]-north); }

    /** Compass bearing to the target, 0 = north. */
    double bearing(){
        return (Math.toDegrees(Math.atan2(SPOTS[target][0]-east,SPOTS[target][1]-north))+360)%360;
    }

    int reached(){
        int n=0;
        for(boolean b:done)if(b)n++;
        return n;
    }

    /** heading is the direction of travel in degrees, or negative when standing. */
    String instruction(double heading){
        if(!centered)return "Waiting for a fix to start the loop";
        if(target<0)return "Loop complete. Finish the route.";
        double to=bearing();
        String[] names={"north","north-east","east","south-east","south","south-west","west","north-west"};
        String[] arrows={"↑","↗","→","↘","↓","↙","←","↖"};
        int sector=(int)Math.round(to/45)%8;
        String text="Walk "+Math.max(5,Math.round(distance(target)/5)*5)+" m "+names[sector]+" "+arrows[sector];
        if(heading>=0){
            double turn=(to-heading+540)%360-180;
            text+="\n"+(Math.abs(turn)<=35?"Straight ahead":Math.abs(turn)>=145?"Turn around":turn>0?"Turn right":"Turn left");
        }
        return text;
    }
}
